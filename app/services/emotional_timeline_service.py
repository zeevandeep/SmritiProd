"""
Emotional Timeline Service

Handles business logic for emotional momentum timeline:
- Aggregating memory anchors by week (Sunday-Saturday)
- Categorizing emotions as positive/negative/neutral
- Calculating weekly emotion scores
- Extracting dominant emotions per week
"""
import logging
from datetime import datetime, date, timedelta
from typing import List, Dict, Any, Optional
from uuid import UUID
from collections import Counter, defaultdict

from sqlalchemy.orm import Session
from sqlalchemy import func, and_

from app.models.models import MemoryAnchor

logger = logging.getLogger(__name__)

# Emotion categorization
POSITIVE_EMOTIONS = {
    'joy', 'joyful', 'happy', 'happiness', 'grateful', 'gratitude', 
    'peace', 'peaceful', 'hope', 'hopeful', 'love', 'loving', 
    'content', 'contentment', 'excited', 'excitement', 'proud', 
    'confidence', 'confident', 'optimistic', 'optimism', 'energized',
    'calm', 'relaxed', 'satisfied', 'thankful', 'blessed', 'encouraged'
}

NEGATIVE_EMOTIONS = {
    'anxiety', 'anxious', 'stress', 'stressed', 'sad', 'sadness',
    'anger', 'angry', 'fear', 'fearful', 'overwhelm', 'overwhelmed',
    'worry', 'worried', 'frustrated', 'frustration', 'lonely', 'loneliness',
    'depressed', 'depression', 'guilt', 'shame', 'jealous', 'jealousy',
    'confused', 'confusion', 'hopeless', 'despair', 'nervous', 'tense'
}

NEUTRAL_EMOTIONS = {
    'thoughtful', 'thinking', 'curious', 'curiosity', 'reflective',
    'contemplative', 'wondering', 'questioning', 'observing', 'aware',
    'mindful', 'present', 'focused', 'attentive', 'processing'
}


class EmotionalTimelineService:
    """Service for generating emotional momentum timeline data."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_week_start_date(self, target_date: Optional[date] = None) -> date:
        """Get the Sunday (start) of the week for a given date."""
        if target_date is None:
            target_date = date.today()
        
        # Calculate days since Sunday
        python_weekday = target_date.weekday()  # Monday=0, Sunday=6
        days_since_sunday = (python_weekday + 1) % 7  # Convert to Sunday=0 system
        week_start = target_date - timedelta(days=days_since_sunday)
        return week_start
    
    def categorize_emotion(self, emotion: str) -> str:
        """Categorize an emotion tag as positive, negative, or neutral."""
        emotion_lower = emotion.lower().strip()
        
        if emotion_lower in POSITIVE_EMOTIONS:
            return 'positive'
        elif emotion_lower in NEGATIVE_EMOTIONS:
            return 'negative'
        elif emotion_lower in NEUTRAL_EMOTIONS:
            return 'neutral'
        else:
            # If unknown, try to infer from common patterns
            if any(word in emotion_lower for word in ['happy', 'joy', 'peace', 'love', 'hope']):
                return 'positive'
            elif any(word in emotion_lower for word in ['sad', 'angry', 'fear', 'stress', 'worry']):
                return 'negative'
            else:
                return 'neutral'
    
    def calculate_emotion_score(self, emotions: Dict[str, int]) -> float:
        """
        Calculate emotion score from categorized emotions.
        
        Score = (positive_count - negative_count) / total_count
        Range: -1.0 (fully negative) to +1.0 (fully positive)
        """
        positive = emotions.get('positive', 0)
        negative = emotions.get('negative', 0)
        neutral = emotions.get('neutral', 0)
        
        total = positive + negative + neutral
        
        if total == 0:
            return 0.0
        
        score = (positive - negative) / total
        return round(score, 2)
    
    def get_emotional_timeline(self, user_id: UUID, days: int = 90) -> List[Dict[str, Any]]:
        """
        Get emotional timeline data for a user over the last N days.
        
        Returns list of weekly data with emotion scores and dominant emotions.
        """
        # Calculate date range
        end_date = date.today()
        start_date = end_date - timedelta(days=days)
        
        # Get memory anchors for the period
        anchors = self.db.query(MemoryAnchor).filter(
            and_(
                MemoryAnchor.user_id == user_id,
                func.date(MemoryAnchor.created_at) >= start_date,
                func.date(MemoryAnchor.created_at) <= end_date
            )
        ).order_by(MemoryAnchor.created_at).all()
        
        if not anchors:
            return []
        
        # Group anchors by week (Sunday-Saturday)
        weeks_data = defaultdict(lambda: {
            'anchors': [],
            'emotion_counts': Counter(),
            'categorized_emotions': {'positive': 0, 'negative': 0, 'neutral': 0},
            'all_emotions': []
        })
        
        for anchor in anchors:
            if not anchor.tags:
                continue
            
            # Get week start date
            anchor_date = anchor.created_at.date()
            week_start = self.get_week_start_date(anchor_date)
            
            # Store anchor
            weeks_data[week_start]['anchors'].append(anchor)
            
            # Process emotion tags
            for tag in anchor.tags:
                category = self.categorize_emotion(tag)
                weeks_data[week_start]['categorized_emotions'][category] += 1
                weeks_data[week_start]['emotion_counts'][tag.lower()] += 1
                weeks_data[week_start]['all_emotions'].append(tag.lower())
        
        # Build timeline data
        timeline = []
        
        for week_start in sorted(weeks_data.keys()):
            week_data = weeks_data[week_start]
            week_end = week_start + timedelta(days=6)
            
            # Calculate emotion score
            emotion_score = self.calculate_emotion_score(week_data['categorized_emotions'])
            
            # Get top 3 dominant emotions
            dominant_emotions = week_data['emotion_counts'].most_common(3)
            total_emotion_tags = sum(week_data['emotion_counts'].values())
            
            dominant_with_percentage = [
                {
                    'emotion': emotion,
                    'count': count,
                    'percentage': round((count / total_emotion_tags) * 100) if total_emotion_tags > 0 else 0
                }
                for emotion, count in dominant_emotions
            ]
            
            # Determine mood label
            if emotion_score >= 0.5:
                mood_label = "Positive"
                mood_emoji = "😊"
            elif emotion_score >= 0.0:
                mood_label = "Mixed"
                mood_emoji = "😐"
            elif emotion_score >= -0.5:
                mood_label = "Struggling"
                mood_emoji = "😰"
            else:
                mood_label = "Difficult"
                mood_emoji = "😔"
            
            timeline.append({
                'week_start': week_start.isoformat(),
                'week_end': week_end.isoformat(),
                'emotion_score': emotion_score,
                'mood_label': mood_label,
                'mood_emoji': mood_emoji,
                'dominant_emotions': dominant_with_percentage,
                'memory_anchor_count': len(week_data['anchors']),
                'emotion_breakdown': {
                    'positive': week_data['categorized_emotions']['positive'],
                    'negative': week_data['categorized_emotions']['negative'],
                    'neutral': week_data['categorized_emotions']['neutral']
                }
            })
        
        return timeline
    
    def get_timeline_summary(self, user_id: UUID) -> Dict[str, Any]:
        """Get summary statistics for the timeline."""
        timeline = self.get_emotional_timeline(user_id, days=90)
        
        if not timeline:
            return {
                'has_data': False,
                'message': 'No emotional data available yet. Start journaling to see your timeline!'
            }
        
        # Calculate summary stats
        scores = [week['emotion_score'] for week in timeline]
        avg_score = sum(scores) / len(scores) if scores else 0
        
        # Trend detection
        if len(scores) >= 2:
            recent_avg = sum(scores[-4:]) / len(scores[-4:])  # Last 4 weeks
            older_avg = sum(scores[:-4]) / len(scores[:-4]) if len(scores) > 4 else scores[0]
            
            if recent_avg > older_avg + 0.2:
                trend = "improving"
                trend_emoji = "📈"
            elif recent_avg < older_avg - 0.2:
                trend = "declining"
                trend_emoji = "📉"
            else:
                trend = "stable"
                trend_emoji = "→"
        else:
            trend = "insufficient_data"
            trend_emoji = "📊"
        
        return {
            'has_data': True,
            'total_weeks': len(timeline),
            'average_score': round(avg_score, 2),
            'trend': trend,
            'trend_emoji': trend_emoji,
            'current_score': scores[-1] if scores else 0,
            'best_week': max(timeline, key=lambda x: x['emotion_score']) if timeline else None,
            'timeline_data': timeline
        }
