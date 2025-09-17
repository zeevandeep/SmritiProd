"""
Weekly insights management routes for API v1.
"""
from typing import List, Dict, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.services.weekly_insights_service import WeeklyInsightsService
from app.utils.api_auth import get_current_user_from_jwt, verify_user_access

router = APIRouter()


@router.get("/user/{user_id}", response_model=List[Dict[str, Any]])
def get_user_weekly_insights(
    user_id: UUID,
    limit: int = 10,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Get weekly insights for a user.
    
    Args:
        user_id: ID of the user
        limit: Maximum number of insights to return (default: 10)
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        List of weekly insights with decrypted content
        
    Raises:
        HTTPException: If access is denied
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = WeeklyInsightsService(db)
    insights = service.get_user_insights(user_id, limit=limit)
    
    return insights


@router.post("/generate/{user_id}", response_model=Dict[str, Any])
def generate_weekly_insight(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Manually generate a weekly insight for the current week.
    
    This endpoint is primarily for testing and manual generation.
    In production, insights are generated automatically via cron job.
    
    Args:
        user_id: ID of the user
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Generated insight data or error message
        
    Raises:
        HTTPException: If access is denied or generation fails
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = WeeklyInsightsService(db)
    
    # Attempt to create insight for current week
    insight = service.create_insight(user_id)
    
    if insight is None:
        # Check why creation failed (Phase 2: conversation-based eligibility)
        activity_check = service.check_conversation_activity(user_id, service.get_week_start_date())
        
        if not activity_check['eligible']:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "message": "Insufficient conversation activity for weekly insight",
                    "conversation_count": activity_check['conversation_count'],
                    "minimum_required": activity_check['minimum_required']
                }
            )
        
        # Check if insight already exists
        if service.insight_exists_for_week(user_id, service.get_week_start_date()):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Weekly insight already exists for current week"
            )
        
        # Generic error
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate weekly insight"
        )
    
    return {
        "success": True,
        "message": "Weekly insight generated successfully",
        "insight": insight
    }


@router.get("/activity-check/{user_id}", response_model=Dict[str, Any])
def check_weekly_activity(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Check if user has sufficient conversation activity for weekly insight generation.
    
    Args:
        user_id: ID of the user
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Activity check results including eligibility and conversation count
        
    Raises:
        HTTPException: If access is denied
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = WeeklyInsightsService(db)
    week_start = service.get_week_start_date()
    activity_check = service.check_conversation_activity(user_id, week_start)
    
    # Add insight existence check
    insight_exists = service.insight_exists_for_week(user_id, week_start)
    
    return {
        **activity_check,
        "insight_exists": insight_exists,
        "can_generate": activity_check['eligible'] and not insight_exists
    }