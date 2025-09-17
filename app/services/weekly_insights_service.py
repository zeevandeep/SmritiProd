"""
Weekly Insights Service

Handles business logic for generating and managing weekly insights:
- Checking if user has sufficient journal activity
- Generating insights using OpenAI API
- Storing and retrieving insights from database
"""
import logging
from datetime import datetime, date, timedelta
from typing import List, Optional, Dict, Any
from uuid import UUID

from sqlalchemy.orm import Session
from sqlalchemy import func, and_

from app.models.models import WeeklyInsight, Session as JournalSession, User
from app.utils.encryption import encrypt_data, decrypt_data

logger = logging.getLogger(__name__)


class WeeklyInsightsService:
    """Service for managing weekly insights generation and retrieval."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_week_start_date(self, target_date: date = None) -> date:
        """Get the Monday (start) of the week for a given date."""
        if target_date is None:
            target_date = date.today()
        
        # Calculate days since Monday (0=Monday, 6=Sunday)
        days_since_monday = target_date.weekday()
        week_start = target_date - timedelta(days=days_since_monday)
        return week_start
    
    def check_journal_activity(self, user_id: UUID, week_start: date) -> Dict[str, Any]:
        """
        Check if user has sufficient journal activity for the week.
        
        Returns:
            Dict with 'eligible' bool and 'session_count' int
        """
        week_end = week_start + timedelta(days=6)  # Sunday
        
        # Count journal sessions for the week
        session_count = (
            self.db.query(func.count(JournalSession.id))
            .filter(
                and_(
                    JournalSession.user_id == user_id,
                    JournalSession.created_at >= week_start,
                    JournalSession.created_at < week_end + timedelta(days=1),
                    JournalSession.is_user_entry == True  # Only user entries, not AI responses
                )
            )
            .scalar()
        )
        
        # Minimum threshold: 3 journal entries per week
        minimum_entries = 3
        eligible = session_count >= minimum_entries
        
        logger.info(f"User {user_id} journal activity check: {session_count} entries for week {week_start}, eligible: {eligible}")
        
        return {
            'eligible': eligible,
            'session_count': session_count,
            'minimum_required': minimum_entries,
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
            if insight.is_encrypted:
                try:
                    content = decrypt_data(content, str(user_id))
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
    
    def generate_insight_content(self, user_id: UUID, week_start: date) -> str:
        """
        Generate insight content using OpenAI API.
        
        This is a placeholder for now - will be implemented when OpenAI integration is set up.
        The actual implementation will:
        1. Fetch user's journal entries for the week
        2. Send to OpenAI with appropriate prompt
        3. Return the generated insight
        
        Args:
            user_id: User UUID
            week_start: Start date of the week
            
        Returns:
            Generated insight content as string
        """
        # TODO: Implement OpenAI integration
        # For now, return a placeholder
        week_end = week_start + timedelta(days=6)
        
        # Get journal sessions for the week for context
        sessions = (
            self.db.query(JournalSession)
            .filter(
                and_(
                    JournalSession.user_id == user_id,
                    JournalSession.created_at >= week_start,
                    JournalSession.created_at < week_end + timedelta(days=1),
                    JournalSession.is_user_entry == True
                )
            )
            .order_by(JournalSession.created_at)
            .all()
        )
        
        session_count = len(sessions)
        
        # Placeholder insight content using regular string formatting
        insight_content = (
            f"This week ({week_start.strftime('%B %d')} - {week_end.strftime('%B %d, %Y')}), "
            f"you made {session_count} journal entries.\n\n"
            "Your weekly reflection will appear here once OpenAI integration is set up. "
            "This will include:\n\n"
            "• Key themes from your journaling\n"
            "• Emotional patterns observed\n"
            "• Growth areas identified\n"
            "• Positive moments highlighted\n\n"
            "Continue journaling regularly to get richer insights about your thoughts and feelings."
        )
        
        return insight_content
    
    def create_insight(self, user_id: UUID, week_start: date = None) -> Optional[Dict[str, Any]]:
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
        
        # Check journal activity
        activity_check = self.check_journal_activity(user_id, week_start)
        if not activity_check['eligible']:
            logger.info(f"User {user_id} not eligible for insight: {activity_check['session_count']} entries < {activity_check['minimum_required']} required")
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
        
        # Get users with sufficient activity last week
        users_with_activity = (
            self.db.query(JournalSession.user_id)
            .filter(
                and_(
                    JournalSession.created_at >= last_week_start,
                    JournalSession.created_at < last_week_start + timedelta(days=7),
                    JournalSession.is_user_entry == True
                )
            )
            .group_by(JournalSession.user_id)
            .having(func.count(JournalSession.id) >= 3)  # Minimum threshold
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