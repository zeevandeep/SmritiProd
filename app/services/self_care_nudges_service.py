"""
Self Care Nudges Service

Handles business logic for generating and managing weekly self-care recommendations:
- Aggregating memory anchor data (emotions, topics, insights)
- Generating personalized nudges using OpenAI API
- Storing and retrieving nudges from database
"""
import logging
import json
import os
from datetime import datetime, date, timedelta
from typing import List, Optional, Dict, Any
from uuid import UUID
from collections import Counter

from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from openai import OpenAI

from app.models.models import SelfCareNudge, MemoryAnchor
from app.utils.encryption import encrypt_data, decrypt_data
from app.services.user_entity_service import UserEntityService

logger = logging.getLogger(__name__)

# OpenAI configuration
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
openai_client = OpenAI(api_key=OPENAI_API_KEY)

# Self-care nudge generation prompts
SELF_CARE_NUDGE_SYSTEM_PROMPT = """You are a compassionate mental wellness companion generating personalized self-care recommendations.

Based on this person's emotional patterns and journal topics from the past week, create 3-5 actionable "Self Care Nudges" - gentle suggestions for reflection, journaling prompts, or self-care activities.

GUIDELINES:
1. Be warm, supportive, and non-judgmental
2. Address patterns you notice (recurring emotions, unresolved topics)
3. Suggest specific, actionable prompts or activities
4. Mix reflective journaling prompts with practical self-care tips
5. If stress/anxiety is high, prioritize grounding activities
6. If emotions are positive, encourage gratitude and growth reflection
7. Keep titles brief and inviting (5-8 words)
8. Keep descriptions warm and concise (1-2 sentences)

OUTPUT FORMAT (JSON):
{
  "nudges": [
    {
      "title": "Brief, inviting title (5-8 words)",
      "description": "Warm explanation of why this matters (1-2 sentences)",
      "action_type": "journal_prompt" | "self_care_activity" | "reflection_question",
      "action_text": "The actual prompt/suggestion"
    }
  ],
  "weekly_theme": "One sentence capturing their emotional journey this week"
}

EXAMPLES OF ACTION TYPES:
- journal_prompt: "What would 'enough' look like in my work this week?"
- self_care_activity: "Take a 10-minute walk in nature and notice three things that make you feel calm"
- reflection_question: "What am I both nervous and excited about right now?"

Generate thoughtful, personalized nudges that resonate with their specific patterns."""

SELF_CARE_NUDGE_USER_PROMPT = """Based on this person's patterns from the past week, generate 3-5 personalized self-care nudges:

USER DATA:
- Emotions experienced: {emotion_summary}
- Topics explored: {topics_summary}
- Key insights: {insights_summary}
- Active journaling days: {session_count}

Create nudges that:
1. Address their specific emotional patterns
2. Connect to the topics they're exploring
3. Provide gentle, actionable guidance
4. Vary between journaling prompts, self-care activities, and reflection questions

Respond with JSON in the format specified in your system prompt."""


class SelfCareNudgesService:
    """Service for managing self-care nudges generation and retrieval."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_period_dates(self, target_date: Optional[date] = None, days: int = 7) -> tuple[date, date]:
        """
        Get period start and end dates for a rolling window.
        
        Args:
            target_date: Reference date (defaults to today)
            days: Number of days to look back (default 7)
            
        Returns:
            Tuple of (period_start, period_end)
        """
        if target_date is None:
            target_date = date.today()
        
        period_end = target_date
        period_start = target_date - timedelta(days=days - 1)  # -6 days for 7-day window
        
        return period_start, period_end
    
    def check_memory_anchor_eligibility(self, user_id: UUID, period_start: date, period_end: date) -> Dict[str, Any]:
        """
        Check if user has sufficient memory anchors for the period.
        
        Eligibility criteria: 2+ memory anchors from the last 7 days
        
        Args:
            user_id: User UUID
            period_start: Start date of period
            period_end: End date of period
            
        Returns:
            Dict with 'eligible' bool and 'memory_anchor_count' int
        """
        # Count memory anchors for the period
        # Use < period_end + 1 day to include all anchors on the final day
        memory_anchor_count = (
            self.db.query(func.count(MemoryAnchor.id))
            .filter(
                and_(
                    MemoryAnchor.user_id == user_id,
                    MemoryAnchor.created_at >= period_start,
                    MemoryAnchor.created_at < period_end + timedelta(days=1)
                )
            )
            .scalar() or 0
        )
        
        # Minimum threshold: 2 memory anchors per 7-day period
        minimum_anchors = 2
        eligible = memory_anchor_count >= minimum_anchors
        
        logger.info(f"User {user_id} self-care eligibility check: {memory_anchor_count} memory anchors for period {period_start} to {period_end}, eligible: {eligible}")
        
        return {
            'eligible': eligible,
            'memory_anchor_count': memory_anchor_count,
            'minimum_required': minimum_anchors,
            'period_start': period_start,
            'period_end': period_end
        }
    
    def nudges_exist_for_period(self, user_id: UUID, period_start: date) -> bool:
        """
        Check if nudges already exist for the given period.
        
        Prevents duplicate nudge generation by checking if nudges with the same
        period_start already exist for this user.
        
        Args:
            user_id: User UUID
            period_start: Start date of the 7-day period
            
        Returns:
            True if nudges exist, False otherwise
        """
        existing_nudges = (
            self.db.query(SelfCareNudge)
            .filter(
                and_(
                    SelfCareNudge.user_id == user_id,
                    SelfCareNudge.week_start_date == period_start
                )
            )
            .first()
        )
        
        return existing_nudges is not None
    
    def aggregate_memory_anchor_data(self, user_id: UUID, start_date: date, end_date: date) -> Dict[str, Any]:
        """
        Aggregate memory anchor data (emotions, topics, insights) from the specified date range.
        
        Args:
            user_id: User UUID
            start_date: Start of date range
            end_date: End of date range
            
        Returns:
            Dict with emotion_frequency, top_topics, insights_summary, and session_count
        """
        # Get all memory anchors for the week
        memory_anchors = (
            self.db.query(MemoryAnchor)
            .filter(
                and_(
                    MemoryAnchor.user_id == user_id,
                    MemoryAnchor.created_at >= start_date,
                    MemoryAnchor.created_at < end_date + timedelta(days=1)
                )
            )
            .all()
        )
        
        # Aggregate emotions (tags)
        all_emotions = []
        all_topics = []
        all_insights = []
        
        for anchor in memory_anchors:
            # Decrypt if needed
            if anchor.is_encrypted:
                try:
                    if anchor.tags:
                        # Tags are stored as text, need to decrypt
                        decrypted_tags = decrypt_data(str(anchor.tags), str(user_id))
                        tags = json.loads(decrypted_tags) if isinstance(decrypted_tags, str) else decrypted_tags
                        all_emotions.extend(tags if isinstance(tags, list) else [])
                    
                    if anchor.topics:
                        decrypted_topics = decrypt_data(str(anchor.topics), str(user_id))
                        topics = json.loads(decrypted_topics) if isinstance(decrypted_topics, str) else decrypted_topics
                        all_topics.extend(topics if isinstance(topics, list) else [])
                    
                    if anchor.insight:
                        decrypted_insight = decrypt_data(str(anchor.insight), str(user_id))
                        all_insights.append(decrypted_insight)
                except Exception as e:
                    logger.error(f"Failed to decrypt memory anchor {anchor.id}: {e}")
            else:
                # Not encrypted, use directly
                if anchor.tags:
                    all_emotions.extend(anchor.tags if isinstance(anchor.tags, list) else [])
                if anchor.topics:
                    all_topics.extend(anchor.topics if isinstance(anchor.topics, list) else [])
                if anchor.insight:
                    all_insights.append(anchor.insight)
        
        # Count emotion frequencies
        emotion_counter = Counter(all_emotions)
        emotion_frequency = dict(emotion_counter.most_common(10))  # Top 10 emotions
        
        # Get top topics
        topic_counter = Counter(all_topics)
        top_topics = [topic for topic, _ in topic_counter.most_common(8)]  # Top 8 topics
        
        # Prepare insights summary (first 5 insights)
        insights_summary = all_insights[:5]
        
        logger.info(f"Aggregated data for user {user_id}: {len(memory_anchors)} memory anchors, {len(emotion_frequency)} unique emotions, {len(top_topics)} topics")
        
        return {
            'emotion_frequency': emotion_frequency,
            'top_topics': top_topics,
            'insights_summary': insights_summary,
            'session_count': len(memory_anchors)
        }
    
    def generate_nudges_for_period(self, user_id: UUID, period_start: date, period_end: date) -> Dict[str, Any]:
        """
        Generate self-care nudges for a user for the specified period.
        
        Args:
            user_id: User UUID
            period_start: Start date of the 7-day period
            period_end: End date of the 7-day period
            
        Returns:
            Dict with nudges array and weekly_theme
        """
        # Check if nudges already exist
        if self.nudges_exist_for_period(user_id, period_start):
            logger.info(f"Nudges already exist for user {user_id} period {period_start}")
            return None
        
        # Check eligibility
        eligibility = self.check_memory_anchor_eligibility(user_id, period_start, period_end)
        if not eligibility['eligible']:
            logger.warning(f"User {user_id} not eligible for nudges (only {eligibility['memory_anchor_count']} memory anchors)")
            return None
        
        # Aggregate memory anchor data
        aggregated_data = self.aggregate_memory_anchor_data(user_id, period_start, period_end)
        
        # Format data for OpenAI prompt
        emotion_summary = ", ".join([f"{emotion} ({count})" for emotion, count in aggregated_data['emotion_frequency'].items()])
        topics_summary = ", ".join(aggregated_data['top_topics'][:8])
        insights_summary = "\n- ".join(aggregated_data['insights_summary'][:5])
        session_count = aggregated_data['session_count']
        
        if not emotion_summary:
            emotion_summary = "No specific emotions captured this week"
        if not topics_summary:
            topics_summary = "General self-reflection"
        if not insights_summary:
            insights_summary = "No specific insights captured"
        
        # Get entity context for personalization
        entity_service = UserEntityService(self.db)
        entity_context = entity_service.format_context_for_ai(user_id)
        
        # Prepend entity context if available
        if entity_context:
            entity_context += "\n\n"
        
        # Generate nudges using OpenAI
        try:
            user_prompt = entity_context + SELF_CARE_NUDGE_USER_PROMPT.format(
                emotion_summary=emotion_summary,
                topics_summary=topics_summary,
                insights_summary=insights_summary,
                session_count=session_count
            )
            
            logger.info(f"Generating nudges for user {user_id} period {period_start} to {period_end}")
            
            response = openai_client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "system", "content": SELF_CARE_NUDGE_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt}
                ],
                response_format={"type": "json_object"},
                temperature=0.8,
                max_tokens=1500
            )
            
            # Parse response
            result = json.loads(response.choices[0].message.content)
            nudges = result.get('nudges', [])
            weekly_theme = result.get('weekly_theme', 'Your week of self-discovery')
            
            # Validate nudges structure
            for nudge in nudges:
                if not all(key in nudge for key in ['title', 'description', 'action_type', 'action_text']):
                    logger.error(f"Invalid nudge structure: {nudge}")
                    return None
            
            logger.info(f"Successfully generated {len(nudges)} nudges for user {user_id}")
            
            # Store in database
            self.store_nudges(user_id, period_start, nudges, weekly_theme)
            
            return {
                'nudges': nudges,
                'weekly_theme': weekly_theme
            }
            
        except Exception as e:
            logger.error(f"Failed to generate nudges for user {user_id}: {e}")
            return None
    
    def store_nudges(self, user_id: UUID, period_start: date, nudges: List[Dict], weekly_theme: str) -> None:
        """
        Store generated nudges in the database with encryption.
        
        Args:
            user_id: User UUID
            period_start: Start date of the 7-day period
            nudges: List of nudge dictionaries
            weekly_theme: Weekly theme string
        """
        try:
            # Convert nudges to JSON string
            nudges_json = json.dumps(nudges)
            
            # Encrypt data
            encrypted_nudges = encrypt_data(nudges_json, str(user_id))
            encrypted_theme = encrypt_data(weekly_theme, str(user_id))
            
            # Create database record
            nudge_record = SelfCareNudge(
                user_id=user_id,
                week_start_date=period_start,  # Note: column name kept for backwards compatibility
                nudges_data=encrypted_nudges,
                weekly_theme=encrypted_theme,
                is_encrypted=True
            )
            
            self.db.add(nudge_record)
            self.db.commit()
            
            logger.info(f"Stored nudges for user {user_id} period {period_start}")
            
        except Exception as e:
            logger.error(f"Failed to store nudges for user {user_id}: {e}")
            self.db.rollback()
            raise
    
    def get_current_period_nudges(self, user_id: UUID) -> Optional[Dict[str, Any]]:
        """
        Get self-care nudges for the current 7-day period.
        
        Uses a flexible matching strategy:
        1. First tries exact match on week_start_date
        2. Falls back to finding the most recent nudge within a 10-day window
        
        This handles cases where:
        - Nudges were generated on different days
        - Rolling 7-day windows create overlapping periods
        - Cron jobs may have been missed or delayed
        
        Args:
            user_id: User UUID
            
        Returns:
            Dict with nudges and weekly_theme, or None if no nudges exist
        """
        period_start, period_end = self.get_period_dates()
        
        # Try exact match first (ideal case)
        nudge_record = (
            self.db.query(SelfCareNudge)
            .filter(
                and_(
                    SelfCareNudge.user_id == user_id,
                    SelfCareNudge.week_start_date == period_start
                )
            )
            .first()
        )
        
        # If no exact match, find the most recent nudge within a reasonable window
        # (within 10 days of current period_start to handle overlapping periods)
        if not nudge_record:
            lookback_start = period_start - timedelta(days=10)
            lookahead_end = period_start + timedelta(days=10)
            
            nudge_record = (
                self.db.query(SelfCareNudge)
                .filter(
                    and_(
                        SelfCareNudge.user_id == user_id,
                        SelfCareNudge.week_start_date >= lookback_start,
                        SelfCareNudge.week_start_date <= lookahead_end
                    )
                )
                .order_by(SelfCareNudge.week_start_date.desc())
                .first()
            )
            
            if nudge_record:
                logger.info(
                    f"No exact match for period {period_start}, using nudge from {nudge_record.week_start_date} "
                    f"(fallback within 10-day window)"
                )
        
        if not nudge_record:
            return None
        
        # Decrypt data
        try:
            nudges_data = nudge_record.nudges_data
            weekly_theme = nudge_record.weekly_theme
            
            if nudge_record.is_encrypted:
                nudges_json = decrypt_data(str(nudges_data), str(user_id))
                weekly_theme = decrypt_data(str(weekly_theme), str(user_id))
            else:
                nudges_json = nudges_data
            
            nudges = json.loads(nudges_json) if isinstance(nudges_json, str) else nudges_json
            
            return {
                'nudges': nudges,
                'weekly_theme': weekly_theme,
                'week_start_date': nudge_record.week_start_date,
                'created_at': nudge_record.created_at
            }
            
        except Exception as e:
            logger.error(f"Failed to decrypt nudges for user {user_id}: {e}")
            return None
    
    def get_user_nudges_history(self, user_id: UUID, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Retrieve user's nudges history, ordered by most recent first.
        
        Args:
            user_id: User UUID
            limit: Maximum number of weeks to return
            
        Returns:
            List of nudge dictionaries with decrypted content
        """
        nudge_records = (
            self.db.query(SelfCareNudge)
            .filter(SelfCareNudge.user_id == user_id)
            .order_by(SelfCareNudge.week_start_date.desc())
            .limit(limit)
            .all()
        )
        
        history = []
        for record in nudge_records:
            try:
                nudges_data = record.nudges_data
                weekly_theme = record.weekly_theme
                
                if record.is_encrypted:
                    nudges_json = decrypt_data(str(nudges_data), str(user_id))
                    weekly_theme = decrypt_data(str(weekly_theme), str(user_id))
                else:
                    nudges_json = nudges_data
                
                nudges = json.loads(nudges_json) if isinstance(nudges_json, str) else nudges_json
                
                history.append({
                    'id': record.id,
                    'nudges': nudges,
                    'weekly_theme': weekly_theme,
                    'week_start_date': record.week_start_date,
                    'created_at': record.created_at
                })
                
            except Exception as e:
                logger.error(f"Failed to decrypt nudge record {record.id}: {e}")
                continue
        
        return history
