"""
Weekly Insights Service

Handles business logic for generating and managing weekly insights:
- Checking if user has sufficient journal activity
- Generating insights using OpenAI API
- Storing and retrieving insights from database
"""
import logging
import json
import os
from datetime import datetime, date, timedelta
from typing import List, Optional, Dict, Any
from uuid import UUID

from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from openai import OpenAI

from app.models.models import WeeklyInsight, Session as JournalSession, MemoryAnchor, User
from app.utils.encryption import encrypt_data, decrypt_data

logger = logging.getLogger(__name__)

# OpenAI configuration
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
openai_client = OpenAI(api_key=OPENAI_API_KEY)

# Weekly insight generation prompts
WEEKLY_INSIGHT_SYSTEM_PROMPT = """You are a thoughtful AI assistant that helps users understand patterns in their weekly conversations and self-reflection.

You will be provided with memory anchors from the user's conversations this week. Each anchor contains:
- A summary of what they explored
- An insight about their self-reflection patterns  
- Concrete topics they discussed
- Thematic tags

Your task is to create a cohesive weekly insight that:
1. Identifies meaningful patterns across their conversations
2. Highlights personal growth or recurring themes
3. Provides gentle, supportive observations about their journey
4. Connects different conversation topics into a larger narrative

FORMATTING REQUIREMENTS:
- Structure your response with clear headings (using ## for headings)
- Break content into logical paragraphs separated by double line breaks (\n\n)
- Use 2-4 main sections with descriptive headings
- Keep the tone warm, personal, and encouraging
- Focus on growth, connections, and self-awareness

Provide the insight in JSON format with a single 'insight' field containing the weekly reflection with proper paragraph breaks and headings."""

WEEKLY_INSIGHT_USER_PROMPT = """Based on these memory anchors from this week's conversations, create a thoughtful weekly insight:

{memory_anchors_formatted}

Generate a personalized insight that weaves together the themes, topics, and patterns from these conversations into a meaningful reflection on their week. 

Structure your response with:
- 2-4 main sections with clear ## headings (e.g., "## Key Themes This Week", "## Personal Growth Patterns", "## Looking Forward")
- Each section should have 1-2 paragraphs separated by double line breaks (\n\n)
- Use meaningful, descriptive headings that reflect their specific journey

Respond with JSON in this format: {{"insight": "## Your First Heading\n\nFirst paragraph here.\n\nSecond paragraph here.\n\n## Your Second Heading\n\nNext section content..."}}"""


class WeeklyInsightsService:
    """Service for managing weekly insights generation and retrieval."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_week_start_date(self, target_date: Optional[date] = None) -> date:
        """Get the Sunday (start) of the week for a given date."""
        if target_date is None:
            target_date = date.today()
        
        # Calculate days since Sunday (0=Monday, 6=Sunday in Python's weekday())
        # Convert to Sunday-based: Sunday=0, Monday=1, ..., Saturday=6
        python_weekday = target_date.weekday()  # Monday=0, Sunday=6
        days_since_sunday = (python_weekday + 1) % 7  # Convert to Sunday=0 system
        week_start = target_date - timedelta(days=days_since_sunday)
        return week_start
    
    def check_conversation_activity(self, user_id: UUID, week_start: date) -> Dict[str, Any]:
        """
        Check if user has sufficient conversation activity for the week.
        
        Phase 2 criteria: 2+ unique conversation_ids from ALL sessions (journal entries AND Ask Smriti conversations)
        
        Returns:
            Dict with 'eligible' bool and 'conversation_count' int
        """
        week_end = week_start + timedelta(days=6)  # Sunday
        
        # Count unique conversation_ids for the week (both journal entries AND conversations)
        unique_conversations = (
            self.db.query(func.count(func.distinct(JournalSession.conversation_id)))
            .filter(
                and_(
                    JournalSession.user_id == user_id,
                    JournalSession.conversation_id.isnot(None),  # Any session with conversation_id
                    JournalSession.created_at >= week_start,
                    JournalSession.created_at < week_end + timedelta(days=1),
                    JournalSession.is_user_entry == True  # Only user entries, not AI responses
                )
            )
            .scalar() or 0
        )
        
        # Minimum threshold: 2 unique conversations per week
        minimum_conversations = 2
        eligible = unique_conversations >= minimum_conversations
        
        logger.info(f"User {user_id} conversation activity check: {unique_conversations} unique conversations for week {week_start}, eligible: {eligible}")
        
        return {
            'eligible': eligible,
            'conversation_count': unique_conversations,
            'minimum_required': minimum_conversations,
            'week_start': week_start,
            'week_end': week_end
        }
    
    def insight_exists_for_week(self, user_id: UUID, week_start: date) -> bool:
        """Check if an insight already exists for the given week."""
        existing_insight = (
            self.db.query(WeeklyInsight)
            .filter(
                and_(
                    WeeklyInsight.user_id == user_id,
                    WeeklyInsight.week_start_date == week_start
                )
            )
            .first()
        )
        
        return existing_insight is not None
    
    def get_user_insights(self, user_id: UUID, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Retrieve user's weekly insights, ordered by most recent first.
        
        Args:
            user_id: User UUID
            limit: Maximum number of insights to return
            
        Returns:
            List of insight dictionaries with decrypted content
        """
        insights = (
            self.db.query(WeeklyInsight)
            .filter(WeeklyInsight.user_id == user_id)
            .order_by(WeeklyInsight.week_start_date.desc())
            .limit(limit)
            .all()
        )
        
        response_insights = []
        for insight in insights:
            # Decrypt content if needed
            content = insight.insight_content
            if insight.is_encrypted and content:
                try:
                    content = decrypt_data(str(content), str(user_id))
                except Exception as e:
                    logger.error(f"Failed to decrypt insight {insight.id}: {e}")
                    content = "Unable to decrypt insight content"
            
            response_insights.append({
                'id': insight.id,
                'user_id': insight.user_id,
                'week_start_date': insight.week_start_date,
                'insight_content': content,
                'created_at': insight.created_at
            })
        
        return response_insights
    
    def get_last_week_insight(self, user_id: UUID) -> Dict[str, Any]:
        """
        Get last week's insight for a user.
        
        Args:
            user_id: User UUID
            
        Returns:
            Dict with insight data or None if no insight exists, plus last week dates
        """
        # Calculate last week's start date
        last_week_start = self.get_week_start_date() - timedelta(days=7)
        last_week_end = last_week_start + timedelta(days=6)
        
        # Try to find insight for last week
        insight = (
            self.db.query(WeeklyInsight)
            .filter(
                and_(
                    WeeklyInsight.user_id == user_id,
                    WeeklyInsight.week_start_date == last_week_start
                )
            )
            .first()
        )
        
        result = {
            'last_week_start': last_week_start,
            'last_week_end': last_week_end,
            'insight': None
        }
        
        if insight:
            # Decrypt content if needed
            content = insight.insight_content
            if insight.is_encrypted:
                try:
                    content = decrypt_data(content, str(user_id))
                except Exception as e:
                    logger.error(f"Failed to decrypt last week insight {insight.id}: {e}")
                    content = "Unable to decrypt insight content"
            
            result['insight'] = {
                'id': insight.id,
                'user_id': insight.user_id,
                'week_start_date': insight.week_start_date,
                'insight_content': content,
                'created_at': insight.created_at
            }
        
        return result
    
    def get_weekly_memory_anchors(self, user_id: UUID, week_start: date) -> List[MemoryAnchor]:
        """
        Get memory anchors created from the target week's conversations.
        
        Args:
            user_id: User UUID
            week_start: Start date of the week
            
        Returns:
            List of MemoryAnchor objects from the week
        """
        week_end = week_start + timedelta(days=6)  # Sunday
        
        memory_anchors = (
            self.db.query(MemoryAnchor)
            .filter(
                and_(
                    MemoryAnchor.user_id == user_id,
                    MemoryAnchor.created_at >= week_start,
                    MemoryAnchor.created_at < week_end + timedelta(days=1)
                )
            )
            .order_by(MemoryAnchor.created_at.asc())
            .all()
        )
        
        logger.info(f"Found {len(memory_anchors)} memory anchors for user {user_id}, week {week_start}")
        return memory_anchors
    
    def format_memory_anchors_for_prompt(self, memory_anchors: List[MemoryAnchor], user_id: UUID) -> str:
        """
        Format memory anchors into a readable string for the OpenAI prompt.
        
        Args:
            memory_anchors: List of MemoryAnchor objects
            user_id: User UUID for decryption
            
        Returns:
            Formatted string containing anchor information
        """
        if not memory_anchors:
            return "No memory anchors found for this week."
        
        formatted_anchors = []
        
        for i, anchor in enumerate(memory_anchors, 1):
            # Decrypt content if needed
            summary = anchor.summary_text
            insight = anchor.insight or ""
            
            if anchor.is_encrypted:
                try:
                    summary = decrypt_data(summary, str(user_id))
                    if insight:
                        insight = decrypt_data(insight, str(user_id))
                except Exception as e:
                    logger.error(f"Failed to decrypt memory anchor {anchor.id}: {e}")
                    continue
            
            # Format anchor information
            anchor_text = f"Memory Anchor {i}:\n"
            anchor_text += f"Summary: {summary}\n"
            if insight:
                anchor_text += f"Insight: {insight}\n"
            if anchor.topics and len(anchor.topics) > 0:
                anchor_text += f"Topics: {', '.join(anchor.topics)}\n"
            if anchor.tags and len(anchor.tags) > 0:
                anchor_text += f"Tags: {', '.join(anchor.tags)}\n"
            anchor_text += f"Date: {anchor.created_at.strftime('%B %d, %Y')}\n"
            
            formatted_anchors.append(anchor_text)
        
        return "\n---\n".join(formatted_anchors)
    
    def generate_insight_content(self, user_id: UUID, week_start: date) -> str:
        """
        Generate insight content using OpenAI API and memory anchors.
        
        Phase 2 implementation:
        1. Fetch memory anchors from the week
        2. Send formatted anchors to OpenAI with appropriate prompt
        3. Return the generated insight
        
        Args:
            user_id: User UUID
            week_start: Start date of the week
            
        Returns:
            Generated insight content as string
        """
        try:
            # Get memory anchors for the week
            memory_anchors = self.get_weekly_memory_anchors(user_id, week_start)
            
            if not memory_anchors:
                logger.warning(f"No memory anchors found for user {user_id}, week {week_start}")
                week_end = week_start + timedelta(days=6)
                return (
                    f"This week ({week_start.strftime('%B %d')} - {week_end.strftime('%B %d, %Y')}), "
                    "no conversation memory anchors were available to generate insights from. "
                    "Continue having conversations with Smriti to build up memory anchors that can be used for weekly insights."
                )
            
            # Format memory anchors for the prompt
            formatted_anchors = self.format_memory_anchors_for_prompt(memory_anchors, user_id)
            
            # Prepare user prompt
            user_prompt = WEEKLY_INSIGHT_USER_PROMPT.format(
                memory_anchors_formatted=formatted_anchors
            )
            
            # Call OpenAI API
            # Temporarily using gpt-4o due to GPT-5 empty response issue
            response = openai_client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "system", "content": WEEKLY_INSIGHT_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt}
                ],
                response_format={"type": "json_object"},
                max_completion_tokens=1000
            )
            
            content = response.choices[0].message.content
            if not content:
                logger.error("OpenAI returned empty content")
                return "Unable to generate insight at this time. Please try again later."
            
            # Parse JSON response
            try:
                result = json.loads(content)
                insight_content = result.get("insight", "")
                
                if not insight_content:
                    logger.error("OpenAI response missing 'insight' field")
                    return "Unable to generate insight at this time. Please try again later."
                
                logger.info(f"Successfully generated weekly insight for user {user_id}, week {week_start}")
                return insight_content
                
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse OpenAI JSON response: {e}, content: {content}")
                return "Unable to generate insight at this time. Please try again later."
            
        except Exception as e:
            logger.error(f"Failed to generate insight content for user {user_id}: {e}")
            return "Unable to generate insight at this time. Please try again later."
    
    def create_insight(self, user_id: UUID, week_start: Optional[date] = None) -> Optional[Dict[str, Any]]:
        """
        Create a new weekly insight for the user.
        
        Args:
            user_id: User UUID
            week_start: Optional week start date (defaults to current week)
            
        Returns:
            Dict with insight data if created successfully, None if not eligible
        """
        if week_start is None:
            week_start = self.get_week_start_date()
        
        # Check if insight already exists
        if self.insight_exists_for_week(user_id, week_start):
            logger.info(f"Insight already exists for user {user_id}, week {week_start}")
            return None
        
        # Check conversation activity (Phase 2: conversation-based eligibility)
        activity_check = self.check_conversation_activity(user_id, week_start)
        if not activity_check['eligible']:
            logger.info(f"User {user_id} not eligible for insight: {activity_check['conversation_count']} conversations < {activity_check['minimum_required']} required")
            return None
        
        # Generate insight content
        try:
            content = self.generate_insight_content(user_id, week_start)
            
            # Encrypt content
            encrypted_content = encrypt_data(content, str(user_id))
            
            # Create database record
            db_insight = WeeklyInsight(
                user_id=user_id,
                week_start_date=week_start,
                insight_content=encrypted_content,
                is_encrypted=True
            )
            
            self.db.add(db_insight)
            self.db.commit()
            self.db.refresh(db_insight)
            
            logger.info(f"Created weekly insight for user {user_id}, week {week_start}")
            
            # Return response with decrypted content
            return {
                'id': db_insight.id,
                'user_id': db_insight.user_id,
                'week_start_date': db_insight.week_start_date,
                'insight_content': content,  # Return original unencrypted content
                'created_at': db_insight.created_at
            }
            
        except Exception as e:
            logger.error(f"Failed to create insight for user {user_id}: {e}")
            self.db.rollback()
            return None
    
    def get_users_needing_insights(self) -> List[UUID]:
        """
        Get list of user IDs who need weekly insights generated.
        
        This is used by the cron job to identify users who:
        1. Have sufficient journal activity for the past week
        2. Don't already have an insight for that week
        
        Returns:
            List of user UUIDs
        """
        last_week_start = self.get_week_start_date() - timedelta(days=7)
        
        # Get users with sufficient conversation activity last week (Phase 2: 2+ unique conversations from ANY session type)
        users_with_activity = (
            self.db.query(JournalSession.user_id)
            .filter(
                and_(
                    JournalSession.created_at >= last_week_start,
                    JournalSession.created_at < last_week_start + timedelta(days=7),
                    JournalSession.conversation_id.isnot(None),  # Any session with conversation_id (journal + conversations)
                    JournalSession.is_user_entry == True
                )
            )
            .group_by(JournalSession.user_id)
            .having(func.count(func.distinct(JournalSession.conversation_id)) >= 2)  # Minimum 2 unique conversations
            .all()
        )
        
        user_ids_with_activity = [row[0] for row in users_with_activity]
        
        # Filter out users who already have insights for that week
        users_with_existing_insights = (
            self.db.query(WeeklyInsight.user_id)
            .filter(
                and_(
                    WeeklyInsight.user_id.in_(user_ids_with_activity),
                    WeeklyInsight.week_start_date == last_week_start
                )
            )
            .all()
        )
        
        user_ids_with_insights = [row[0] for row in users_with_existing_insights]
        
        # Return users who need insights
        users_needing_insights = [
            user_id for user_id in user_ids_with_activity 
            if user_id not in user_ids_with_insights
        ]
        
        logger.info(f"Found {len(users_needing_insights)} users needing insights for week {last_week_start}")
        return users_needing_insights