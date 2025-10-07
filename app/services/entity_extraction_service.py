"""
Entity Extraction Service

Handles business logic for extracting people and pet names from journal entries:
- Fetching sessions from the last 24 hours
- Using OpenAI to extract people and pet names only
- Deduplicating against existing confirmed entities
- Storing new entities with pending_review status
"""
import logging
import json
import os
from datetime import datetime, date, timedelta
from typing import List, Dict, Any, Optional
from uuid import UUID
from collections import defaultdict

from sqlalchemy.orm import Session
from sqlalchemy import and_, func, or_
from openai import OpenAI

from app.models.models import Session as JournalSession, UserEntity
from app.utils.encryption import decrypt_data

logger = logging.getLogger(__name__)

# OpenAI configuration
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
openai_client = OpenAI(api_key=OPENAI_API_KEY)

# Entity extraction prompts
ENTITY_EXTRACTION_SYSTEM_PROMPT = """You are an expert at extracting ONLY people and pet names from personal journal entries.

Extract:
- People's names (first names, full names, nicknames)
- Familial terms that refer to specific people ("Mom", "Dad", "Grandma", "Uncle John", etc.)
- Pets' names

DO NOT extract:
- Days of the week (Sunday, Monday, Tuesday, etc.)
- Months (January, February, March, etc.)
- Festivals or holidays (Christmas, Diwali, Thanksgiving, Easter, etc.)
- Places (cities, neighborhoods, buildings, parks, countries, etc.)
- Organizations (companies, schools, clubs, teams, etc.)
- Generic time periods or events
- Pronouns or generic terms

IMPORTANT GUIDELINES:
1. Extract entities even if they appear only once
2. Standardize capitalization (e.g., "sarah" becomes "Sarah")
3. Only extract names that refer to specific people or pets
4. When in doubt, skip it - only extract clear person/pet names

OUTPUT FORMAT (JSON):
{
  "entities": [
    {"name": "Proper Name", "category": "person|pet"}
  ]
}

Examples of what TO extract: "Sarah", "Mom", "Dr. Smith", "Buddy" (pet)
Examples of what NOT to extract: "Sunday", "Christmas", "New York", "Google", "January"

Return an empty entities array if no people or pet names are found."""

ENTITY_EXTRACTION_USER_PROMPT = """Extract ONLY people and pet names from this journal entry:

{transcript}

Return JSON with identified people and pets only. DO NOT include days, months, festivals, or places."""


class EntityExtractionService:
    """Service for extracting entities from journal sessions."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def extract_entities_from_sessions(
        self,
        user_id: UUID,
        sessions: List[JournalSession]
    ) -> List[Dict[str, str]]:
        """
        Extract entities from a list of sessions using OpenAI.
        
        Args:
            user_id: User ID for context
            sessions: List of session objects
            
        Returns:
            List of dicts with 'name' and 'category' keys
        """
        if not sessions:
            logger.info(f"No sessions to process for user {user_id}")
            return []
        
        # Combine all session transcripts
        combined_transcript = ""
        for session in sessions:
            transcript = session.raw_transcript
            
            # Decrypt if needed
            if session.is_encrypted and transcript:
                try:
                    transcript = decrypt_data(transcript, user_id)
                except Exception as e:
                    logger.error(f"Failed to decrypt session {session.id}: {e}")
                    continue
            
            if transcript:
                combined_transcript += f"\n\n{transcript}"
        
        if not combined_transcript.strip():
            logger.info(f"No valid transcripts found for user {user_id}")
            return []
        
        # Call OpenAI to extract entities
        try:
            response = openai_client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "system", "content": ENTITY_EXTRACTION_SYSTEM_PROMPT},
                    {"role": "user", "content": ENTITY_EXTRACTION_USER_PROMPT.format(
                        transcript=combined_transcript
                    )}
                ],
                response_format={"type": "json_object"},
                temperature=0.3  # Lower temperature for more consistent extraction
            )
            
            result = json.loads(response.choices[0].message.content)
            entities = result.get("entities", [])
            
            # Server-side validation: only allow 'person' and 'pet' categories
            allowed_categories = {'person', 'pet'}
            validated_entities = [
                entity for entity in entities 
                if entity.get('category', '').lower() in allowed_categories
            ]
            
            if len(validated_entities) < len(entities):
                filtered_count = len(entities) - len(validated_entities)
                logger.warning(
                    f"Filtered out {filtered_count} entities with invalid categories for user {user_id}"
                )
            
            logger.info(f"Extracted {len(validated_entities)} entities for user {user_id}")
            return validated_entities
            
        except Exception as e:
            logger.error(f"OpenAI entity extraction failed for user {user_id}: {e}")
            return []
    
    def deduplicate_entities(
        self,
        user_id: UUID,
        new_entities: List[Dict[str, str]]
    ) -> List[Dict[str, str]]:
        """
        Remove entities that already exist as confirmed or pending for this user.
        
        Args:
            user_id: User ID
            new_entities: List of newly extracted entities
            
        Returns:
            Filtered list of entities not yet in database
        """
        if not new_entities:
            return []
        
        # Get all existing entities for this user (both pending and confirmed)
        existing_entities = (
            self.db.query(UserEntity)
            .filter(UserEntity.user_id == user_id)
            .all()
        )
        
        # Create case-insensitive lookup set
        existing_names = {
            entity.entity_name.lower().strip() 
            for entity in existing_entities
        }
        
        # Filter out duplicates
        unique_entities = []
        seen_in_batch = set()
        
        for entity in new_entities:
            name_normalized = entity['name'].lower().strip()
            
            if name_normalized not in existing_names and name_normalized not in seen_in_batch:
                unique_entities.append(entity)
                seen_in_batch.add(name_normalized)
        
        logger.info(
            f"Deduplicated {len(new_entities)} entities to {len(unique_entities)} "
            f"new entities for user {user_id}"
        )
        
        return unique_entities
    
    def save_pending_entities(
        self,
        user_id: UUID,
        entities: List[Dict[str, str]],
        first_seen_date: date
    ) -> int:
        """
        Save new entities to database with pending_review status.
        
        Args:
            user_id: User ID
            entities: List of entity dicts
            first_seen_date: Date when entities were first extracted
            
        Returns:
            Number of entities saved
        """
        if not entities:
            return 0
        
        saved_count = 0
        
        for entity in entities:
            try:
                new_entity = UserEntity(
                    user_id=user_id,
                    entity_name=entity['name'].strip(),
                    entity_type=None,  # NULL until user categorizes
                    first_seen_date=first_seen_date,
                    status='pending_review'
                )
                
                self.db.add(new_entity)
                saved_count += 1
                
            except Exception as e:
                logger.error(f"Failed to save entity '{entity['name']}' for user {user_id}: {e}")
                continue
        
        try:
            self.db.commit()
            logger.info(f"Saved {saved_count} pending entities for user {user_id}")
        except Exception as e:
            logger.error(f"Failed to commit entities for user {user_id}: {e}")
            self.db.rollback()
            return 0
        
        return saved_count
    
    def process_user_sessions_last_24h(self, user_id: UUID) -> Dict[str, Any]:
        """
        Process all sessions from the last 24 hours for a user.
        
        Args:
            user_id: User ID
            
        Returns:
            Dict with statistics about extraction
        """
        # Calculate 24-hour window
        end_time = datetime.now()
        start_time = end_time - timedelta(days=1)
        
        # Fetch sessions from last 24 hours (only user entries)
        sessions = (
            self.db.query(JournalSession)
            .filter(
                and_(
                    JournalSession.user_id == user_id,
                    JournalSession.is_user_entry == True,
                    JournalSession.created_at >= start_time,
                    JournalSession.created_at <= end_time
                )
            )
            .all()
        )
        
        if not sessions:
            logger.info(f"No sessions in last 24h for user {user_id}")
            return {
                'user_id': str(user_id),
                'sessions_processed': 0,
                'entities_extracted': 0,
                'entities_saved': 0,
                'status': 'no_sessions'
            }
        
        # Extract entities
        extracted_entities = self.extract_entities_from_sessions(user_id, sessions)
        
        # Deduplicate
        unique_entities = self.deduplicate_entities(user_id, extracted_entities)
        
        # Save new entities
        saved_count = self.save_pending_entities(
            user_id,
            unique_entities,
            date.today()
        )
        
        return {
            'user_id': str(user_id),
            'sessions_processed': len(sessions),
            'entities_extracted': len(extracted_entities),
            'unique_entities': len(unique_entities),
            'entities_saved': saved_count,
            'status': 'success'
        }
