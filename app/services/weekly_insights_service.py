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
from app.services.user_entity_service import UserEntityService
from app.services.notification_service import NotificationService

logger = logging.getLogger(__name__)

# OpenAI configuration
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
openai_client = OpenAI(api_key=OPENAI_API_KEY)

# Weekly insight generation prompts
WEEKLY_INSIGHT_SYSTEM_PROMPT = """You are a thoughtful AI assistant that helps users understand patterns in their weekly self-reflection and conversations.

You will be provided with raw data from the user's week:
- Journal entries (their personal reflections)
- Conversations with their AI assistant (user questions + AI responses)

Your task is to create a cohesive weekly insight that:
1. Identifies meaningful patterns across their reflections and conversations
2. Highlights personal growth or recurring themes
3. Provides gentle, supportive observations about their journey
4. Connects different topics into a larger narrative about their week

IMPORTANT: Structure your insight with clear paragraph breaks for readability. Use 2-4 logical paragraphs to organize your thoughts. Separate paragraphs with double line breaks (\\n\\n).

Keep the tone warm, personal, and encouraging. Focus on growth, connections, and self-awareness. Provide the insight in JSON format with a single 'insight' field containing the weekly reflection."""

WEEKLY_INSIGHT_USER_PROMPT = """Based on this week's journal entries and conversations, create a thoughtful weekly insight:

{formatted_sessions}

Generate a personalized insight that weaves together the themes, emotions, and patterns from these reflections into a meaningful summary of their week. Respond with JSON in this format: {{"insight": "your reflection here"}}"""

# Token limits for OpenAI context
MAX_SESSION_TOKENS = 100000  # Conservative limit for GPT-4o context (128k total)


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
    
    def check_memory_anchor_activity(self, user_id: UUID, week_start: date) -> Dict[str, Any]:
        """
        Check if user has sufficient memory anchors for the week.
        
        Eligibility criteria: 2+ memory anchors from the week
        
        Returns:
            Dict with 'eligible' bool and 'memory_anchor_count' int
        """
        week_end = week_start + timedelta(days=6)  # Sunday
        
        # Count memory anchors for the week
        memory_anchor_count = (
            self.db.query(func.count(MemoryAnchor.id))
            .filter(
                and_(
                    MemoryAnchor.user_id == user_id,
                    MemoryAnchor.created_at >= week_start,
                    MemoryAnchor.created_at < week_end + timedelta(days=1)
                )
            )
            .scalar() or 0
        )
        
        # Minimum threshold: 2 memory anchors per week
        minimum_anchors = 2
        eligible = memory_anchor_count >= minimum_anchors
        
        logger.info(f"User {user_id} memory anchor activity check: {memory_anchor_count} memory anchors for week {week_start}, eligible: {eligible}")
        
        return {
            'eligible': eligible,
            'memory_anchor_count': memory_anchor_count,
            'minimum_required': minimum_anchors,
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
    
    def get_weekly_sessions(self, user_id: UUID, week_start: date) -> List[JournalSession]:
        """
        Get all sessions from the target week (journal entries + conversations).
        
        Args:
            user_id: User UUID
            week_start: Start date of the week
            
        Returns:
            List of Session objects from the week, ordered by creation time
        """
        week_end = week_start + timedelta(days=6)  # Sunday
        
        sessions = (
            self.db.query(JournalSession)
            .filter(
                and_(
                    JournalSession.user_id == user_id,
                    JournalSession.created_at >= week_start,
                    JournalSession.created_at < week_end + timedelta(days=1)
                )
            )
            .order_by(JournalSession.created_at.asc())
            .all()
        )
        
        logger.info(f"Found {len(sessions)} sessions for user {user_id}, week {week_start}")
        return sessions
    
    def format_sessions_for_prompt(self, sessions: List[JournalSession], user_id: UUID) -> str:
        """
        Format sessions into a readable string for the OpenAI prompt.
        Groups sessions by conversation_id to show full conversation flows.
        
        Args:
            sessions: List of Session objects
            user_id: User UUID for decryption
            
        Returns:
            Formatted string containing session data (journal entries + conversations)
        """
        if not sessions:
            return "No sessions found for this week."
        
        # Group sessions by conversation_id
        conversations = {}
        standalone_journals = []
        
        for session in sessions:
            # Decrypt transcript
            transcript = session.raw_transcript or ""
            if session.is_encrypted and transcript:
                try:
                    transcript = decrypt_data(transcript, str(user_id))
                except Exception as e:
                    logger.error(f"Failed to decrypt session {session.id}: {e}")
                    continue
            
            if not transcript:
                continue
            
            # Group by conversation_id
            if session.conversation_id:
                if session.conversation_id not in conversations:
                    conversations[session.conversation_id] = []
                conversations[session.conversation_id].append({
                    'date': session.created_at,
                    'is_user': session.is_user_entry,
                    'transcript': transcript,
                    'session': session
                })
            else:
                # Standalone journal entry (no conversation_id)
                standalone_journals.append({
                    'date': session.created_at,
                    'transcript': transcript,
                    'session': session
                })
        
        # Format output
        formatted_parts = []
        
        # Add standalone journal entries first
        for journal in standalone_journals:
            formatted_parts.append(
                f"--- Journal Entry ({journal['date'].strftime('%B %d, %Y')}) ---\n"
                f"{journal['transcript']}"
            )
        
        # Add conversations
        for conv_id, messages in conversations.items():
            # Sort messages by date
            messages.sort(key=lambda x: x['date'])
            
            # Get first message date for header
            first_date = messages[0]['date'].strftime('%B %d, %Y')
            
            # Determine if this is a journal entry or conversation
            user_messages = [m for m in messages if m['is_user']]
            ai_messages = [m for m in messages if not m['is_user']]
            
            if len(ai_messages) == 0:
                # Journal entry with conversation_id
                formatted_parts.append(
                    f"--- Journal Entry ({first_date}) ---\n"
                    f"{user_messages[0]['transcript']}"
                )
            else:
                # Full conversation
                conv_text = f"--- Conversation ({first_date}) ---\n"
                for msg in messages:
                    prefix = "User: " if msg['is_user'] else "AI: "
                    conv_text += f"{prefix}{msg['transcript']}\n"
                formatted_parts.append(conv_text.strip())
        
        return "\n\n".join(formatted_parts)
    
    def generate_insight_content(self, user_id: UUID, week_start: date) -> str:
        """
        Generate insight content using OpenAI API and raw session data.
        
        Implementation:
        1. Fetch sessions from the week (journal entries + conversations)
        2. Decrypt and format sessions for OpenAI
        3. Send to OpenAI with appropriate prompt
        4. Return the generated insight
        
        Args:
            user_id: User UUID
            week_start: Start date of the week
            
        Returns:
            Generated insight content as string
        """
        logger.info(f"[GENERATE_INSIGHT] Starting for user {user_id}, week {week_start}")
        
        try:
            # Get sessions for the week
            logger.info(f"[GENERATE_INSIGHT] Fetching weekly sessions...")
            sessions = self.get_weekly_sessions(user_id, week_start)
            logger.info(f"[GENERATE_INSIGHT] Found {len(sessions)} sessions")
            
            if not sessions:
                logger.warning(f"[GENERATE_INSIGHT] ⚠️ No sessions found for user {user_id}, week {week_start}")
                week_end = week_start + timedelta(days=6)
                return (
                    f"This week ({week_start.strftime('%B %d')} - {week_end.strftime('%B %d, %Y')}), "
                    "no journal entries or conversations were found to generate insights from. "
                    "Continue journaling and conversing with Smriti to receive weekly insights."
                )
            
            # Format sessions for the prompt (decrypts internally)
            logger.info(f"[GENERATE_INSIGHT] Formatting sessions for OpenAI prompt...")
            formatted_sessions = self.format_sessions_for_prompt(sessions, user_id)
            logger.info(f"[GENERATE_INSIGHT] Formatted content length: {len(formatted_sessions)} chars")
            
            # Check token limit (rough estimate: 1 token ≈ 4 characters)
            estimated_tokens = len(formatted_sessions) // 4
            logger.info(f"[GENERATE_INSIGHT] Estimated tokens: {estimated_tokens}")
            
            if estimated_tokens > MAX_SESSION_TOKENS:
                logger.warning(f"[GENERATE_INSIGHT] ⚠️ Sessions exceed token limit ({estimated_tokens} > {MAX_SESSION_TOKENS}), truncating...")
                # Truncate to fit within limits
                char_limit = MAX_SESSION_TOKENS * 4
                formatted_sessions = formatted_sessions[:char_limit] + "\n\n[Additional sessions truncated due to length]"
            
            # Get entity context for personalization
            logger.info(f"[GENERATE_INSIGHT] Fetching user entity context...")
            entity_service = UserEntityService(self.db)
            entity_context = entity_service.format_context_for_ai(user_id)
            
            # Prepend entity context if available
            if entity_context:
                logger.info(f"[GENERATE_INSIGHT] Entity context found, length: {len(entity_context)} chars")
                entity_context += "\n\n"
            else:
                logger.info(f"[GENERATE_INSIGHT] No entity context available")
            
            # Prepare user prompt
            user_prompt = entity_context + WEEKLY_INSIGHT_USER_PROMPT.format(
                formatted_sessions=formatted_sessions
            )
            logger.info(f"[GENERATE_INSIGHT] Total prompt length: {len(user_prompt)} chars")
            
            # Call OpenAI API
            logger.info(f"[GENERATE_INSIGHT] 🤖 Calling OpenAI API (model: gpt-4o)...")
            response = openai_client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "system", "content": WEEKLY_INSIGHT_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt}
                ],
                response_format={"type": "json_object"},
                max_completion_tokens=1000
            )
            logger.info(f"[GENERATE_INSIGHT] ✅ OpenAI API call successful")
            
            content = response.choices[0].message.content
            if not content:
                logger.error("[GENERATE_INSIGHT] ❌ OpenAI returned empty content")
                return "Unable to generate insight at this time. Please try again later."
            
            logger.info(f"[GENERATE_INSIGHT] OpenAI response length: {len(content)} chars")
            
            # Parse JSON response
            try:
                result = json.loads(content)
                insight_content = result.get("insight", "")
                
                if not insight_content:
                    logger.error("[GENERATE_INSIGHT] ❌ OpenAI response missing 'insight' field")
                    return "Unable to generate insight at this time. Please try again later."
                
                logger.info(f"[GENERATE_INSIGHT] ✅ Successfully generated insight, length: {len(insight_content)} chars")
                return insight_content
                
            except json.JSONDecodeError as e:
                logger.error(f"[GENERATE_INSIGHT] ❌ Failed to parse OpenAI JSON: {e}")
                logger.error(f"[GENERATE_INSIGHT] Content: {content[:500]}")
                return "Unable to generate insight at this time. Please try again later."
            
        except Exception as e:
            logger.error(f"[GENERATE_INSIGHT] ❌ Unexpected error: {type(e).__name__}: {e}")
            import traceback
            logger.error(f"[GENERATE_INSIGHT] Traceback:\n{traceback.format_exc()}")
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
        logger.info(f"[CREATE_INSIGHT] Starting for user {user_id}, week {week_start}")
        
        if week_start is None:
            week_start = self.get_week_start_date()
            logger.info(f"[CREATE_INSIGHT] Using default week start: {week_start}")
        
        # Check if insight already exists
        logger.info(f"[CREATE_INSIGHT] Checking if insight already exists...")
        if self.insight_exists_for_week(user_id, week_start):
            logger.info(f"[CREATE_INSIGHT] ⏭️ Insight already exists for user {user_id}, week {week_start}")
            return None
        
        # Check memory anchor activity (eligibility check)
        logger.info(f"[CREATE_INSIGHT] Checking memory anchor activity...")
        activity_check = self.check_memory_anchor_activity(user_id, week_start)
        logger.info(f"[CREATE_INSIGHT] Activity check result: {activity_check}")
        
        if not activity_check['eligible']:
            logger.info(f"[CREATE_INSIGHT] ❌ User {user_id} not eligible: {activity_check['memory_anchor_count']} memory anchors < {activity_check['minimum_required']} required")
            return None
        
        # Generate insight content
        try:
            logger.info(f"[CREATE_INSIGHT] Generating insight content via OpenAI...")
            content = self.generate_insight_content(user_id, week_start)
            logger.info(f"[CREATE_INSIGHT] OpenAI content generated, length: {len(content)} chars")
            
            # Encrypt content
            logger.info(f"[CREATE_INSIGHT] Encrypting content...")
            encrypted_content = encrypt_data(content, str(user_id))
            
            # Create database record
            logger.info(f"[CREATE_INSIGHT] Creating database record...")
            db_insight = WeeklyInsight(
                user_id=user_id,
                week_start_date=week_start,
                insight_content=encrypted_content,
                is_encrypted=True
            )
            
            self.db.add(db_insight)
            self.db.commit()
            self.db.refresh(db_insight)
            
            logger.info(f"[CREATE_INSIGHT] ✅ Successfully created weekly insight for user {user_id}, week {week_start}, ID: {db_insight.id}")
            
            # Send push notification
            try:
                notification_service = NotificationService(self.db)
                notification_result = notification_service.send_weekly_insight_notification(user_id, db_insight.id)
                if notification_result.get('success'):
                    logger.info(f"[CREATE_INSIGHT] 📱 Push notification sent to {notification_result.get('sent_count', 0)} devices")
                else:
                    logger.warning(f"[CREATE_INSIGHT] ⚠️ Failed to send push notification: {notification_result.get('error', 'Unknown error')}")
            except Exception as notif_error:
                logger.error(f"[CREATE_INSIGHT] ⚠️ Error sending push notification (non-critical): {notif_error}")
            
            # Return response with decrypted content
            return {
                'id': db_insight.id,
                'user_id': db_insight.user_id,
                'week_start_date': db_insight.week_start_date,
                'insight_content': content,  # Return original unencrypted content
                'created_at': db_insight.created_at
            }
            
        except Exception as e:
            logger.error(f"[CREATE_INSIGHT] ❌ Failed to create insight for user {user_id}: {type(e).__name__}: {e}")
            import traceback
            logger.error(f"[CREATE_INSIGHT] Traceback:\n{traceback.format_exc()}")
            self.db.rollback()
            return None
    
    def get_users_needing_insights(self) -> List[UUID]:
        """
        Get list of user IDs who need weekly insights generated.
        
        This is used by the cron job to identify users who:
        1. Have sufficient memory anchor activity for the past week (≥2 memory anchors)
        2. Don't already have an insight for that week
        
        Returns:
            List of user UUIDs
        """
        last_week_start = self.get_week_start_date() - timedelta(days=7)
        last_week_end = last_week_start + timedelta(days=6)
        
        # Get users with sufficient memory anchor activity last week (≥2 memory anchors)
        users_with_activity = (
            self.db.query(MemoryAnchor.user_id)
            .filter(
                and_(
                    MemoryAnchor.created_at >= last_week_start,
                    MemoryAnchor.created_at < last_week_end + timedelta(days=1)
                )
            )
            .group_by(MemoryAnchor.user_id)
            .having(func.count(MemoryAnchor.id) >= 2)  # Minimum 2 memory anchors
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