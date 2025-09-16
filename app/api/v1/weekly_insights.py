"""
Weekly Insights API endpoints for generating and retrieving weekly insights.
"""

from typing import Dict, Any, Optional
from uuid import UUID
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.db.database import get_db
from app.utils.jwt_utils import verify_access_token, verify_refresh_token
from app.services.weekly_insights_service import WeeklyInsightsService

router = APIRouter()

class WeeklyInsight(BaseModel):
    """Weekly insight response model."""
    id: str
    user_id: str
    generated_text: str
    generated_at: datetime
    week_start: datetime
    week_end: datetime
    session_count: int

class WeeklyInsightsResponse(BaseModel):
    """Response model for weekly insights endpoint."""
    insights: Optional[WeeklyInsight] = None
    message: str
    needs_generation: bool = False

def get_current_user_id(request: Request) -> str:
    """Extract current user ID from JWT token."""
    # Check access token in cookies
    access_token = request.cookies.get('smriti_access_token')
    if access_token:
        payload = verify_access_token(access_token)
        if payload and isinstance(payload, dict):
            user_id = payload.get('sub')
            if user_id:
                return user_id
    
    # Check refresh token if access token is invalid
    refresh_token = request.cookies.get('smriti_refresh_token')
    if refresh_token:
        user_id = verify_refresh_token(refresh_token)  # This returns user_id directly
        if user_id:
            return user_id
    
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required"
    )

@router.get("/{user_id}", response_model=WeeklyInsightsResponse)
async def get_weekly_insights(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Get the latest weekly insights for a user.
    
    If it's Sunday and the user has sufficient journal entries, 
    this may trigger generation of new insights.
    """
    try:
        # Verify authentication and user access
        current_user_id = get_current_user_id(request)
        if current_user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied"
            )
        
        # Initialize weekly insights service
        insights_service = WeeklyInsightsService(db, UUID(user_id))
        
        # Get or generate weekly insights
        insights = await insights_service.get_or_generate_weekly_insights()
        
        if insights:
            return WeeklyInsightsResponse(
                insights=WeeklyInsight(
                    id=str(insights.id),
                    user_id=str(insights.user_id),
                    generated_text=insights.generated_text,
                    generated_at=insights.generated_at,
                    week_start=insights.week_start,
                    week_end=insights.week_end,
                    session_count=insights.session_count
                ),
                message="Weekly insights retrieved successfully",
                needs_generation=False
            )
        else:
            return WeeklyInsightsResponse(
                insights=None,
                message="No insights available yet. Keep journaling to unlock weekly insights!",
                needs_generation=False
            )
            
    except HTTPException:
        # Re-raise HTTP exceptions (auth issues)
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to retrieve weekly insights: {str(e)}"
        )

@router.post("/generate/{user_id}", response_model=WeeklyInsightsResponse)
async def generate_weekly_insights(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Manually trigger generation of weekly insights for a user.
    """
    try:
        # Verify authentication and user access
        current_user_id = get_current_user_id(request)
        if current_user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied"
            )
        
        # Initialize weekly insights service
        insights_service = WeeklyInsightsService(db, UUID(user_id))
        
        # Force generation of weekly insights
        insights = await insights_service.generate_weekly_insights()
        
        if insights:
            return WeeklyInsightsResponse(
                insights=WeeklyInsight(
                    id=str(insights.id),
                    user_id=str(insights.user_id),
                    generated_text=insights.generated_text,
                    generated_at=insights.generated_at,
                    week_start=insights.week_start,
                    week_end=insights.week_end,
                    session_count=insights.session_count
                ),
                message="Weekly insights generated successfully",
                needs_generation=False
            )
        else:
            return WeeklyInsightsResponse(
                insights=None,
                message="Unable to generate insights. Please ensure you have sufficient journal entries.",
                needs_generation=False
            )
            
    except HTTPException:
        # Re-raise HTTP exceptions (auth issues)
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate weekly insights: {str(e)}"
        )