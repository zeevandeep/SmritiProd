"""
Emotional timeline management routes for API v1.
"""
from typing import Dict, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.services.emotional_timeline_service import EmotionalTimelineService
from app.utils.api_auth import get_current_user_from_jwt, verify_user_access

router = APIRouter()


@router.get("/{user_id}", response_model=Dict[str, Any])
def get_emotional_timeline(
    user_id: UUID,
    days: int = 90,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Get emotional timeline data for a user.
    
    Args:
        user_id: ID of the user
        days: Number of days to look back (default: 90)
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Timeline data with weekly emotion scores and dominant emotions
        
    Raises:
        HTTPException: If access is denied
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = EmotionalTimelineService(db)
    timeline_data = service.get_emotional_timeline(user_id, days=days)
    
    return {
        "success": True,
        "timeline": timeline_data,
        "total_weeks": len(timeline_data)
    }


@router.get("/{user_id}/summary", response_model=Dict[str, Any])
def get_timeline_summary(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Get summary statistics for emotional timeline.
    
    Args:
        user_id: ID of the user
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Summary statistics including trends and averages
        
    Raises:
        HTTPException: If access is denied
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = EmotionalTimelineService(db)
    summary = service.get_timeline_summary(user_id)
    
    return summary
