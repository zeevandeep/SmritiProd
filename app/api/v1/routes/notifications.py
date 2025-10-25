"""
Push notification management routes for API v1.
"""
from typing import Dict, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from app.db.database import get_db
from app.services.notification_service import NotificationService
from app.utils.api_auth import get_current_user_from_jwt, verify_user_access

router = APIRouter()


class FCMTokenRequest(BaseModel):
    """Request model for FCM token registration."""
    fcm_token: str = Field(..., description="Firebase Cloud Messaging token")
    device_type: str = Field(default="web", description="Device type: android, ios, or web")
    device_id: str | None = Field(default=None, description="Optional unique device identifier")


class FCMTokenResponse(BaseModel):
    """Response model for FCM token operations."""
    success: bool
    message: str


class NotificationStatusResponse(BaseModel):
    """Response model for notification status check."""
    has_active_token: bool
    device_count: int = 0


@router.get("/status", response_model=NotificationStatusResponse)
def get_notification_status(
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Check if the current user has active FCM tokens registered.
    
    Args:
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Status indicating if user has active tokens and device count
    """
    try:
        user_id = UUID(current_user_id)
        service = NotificationService(db)
        
        # Get active tokens for this user
        from app.models.models import UserFCMToken
        active_tokens = db.query(UserFCMToken).filter(
            UserFCMToken.user_id == user_id,
            UserFCMToken.is_active == True
        ).all()
        
        return NotificationStatusResponse(
            has_active_token=len(active_tokens) > 0,
            device_count=len(active_tokens)
        )
    except Exception as e:
        # Return safe default on error
        return NotificationStatusResponse(
            has_active_token=False,
            device_count=0
        )


@router.post("/register-token", response_model=FCMTokenResponse)
def register_fcm_token(
    token_request: FCMTokenRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Register an FCM token for the authenticated user.
    
    Args:
        token_request: FCM token registration data
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Success status and message
        
    Raises:
        HTTPException: If registration fails
    """
    try:
        user_id = UUID(current_user_id)
        
        service = NotificationService(db)
        success = service.register_token(
            user_id=user_id,
            fcm_token=token_request.fcm_token,
            device_type=token_request.device_type,
            device_id=token_request.device_id
        )
        
        if success:
            return FCMTokenResponse(
                success=True,
                message="FCM token registered successfully"
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to register FCM token"
            )
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid user ID format"
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to register FCM token: {str(e)}"
        )


@router.delete("/deactivate-token", response_model=FCMTokenResponse)
def deactivate_fcm_token(
    fcm_token: str,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Deactivate an FCM token.
    
    Args:
        fcm_token: The FCM token to deactivate
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Success status and message
        
    Raises:
        HTTPException: If deactivation fails
    """
    try:
        service = NotificationService(db)
        success = service.deactivate_token(fcm_token)
        
        if success:
            return FCMTokenResponse(
                success=True,
                message="FCM token deactivated successfully"
            )
        else:
            return FCMTokenResponse(
                success=False,
                message="FCM token not found"
            )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to deactivate FCM token: {str(e)}"
        )


@router.get("/test/{user_id}")
def test_notification(
    user_id: UUID,
    notification_type: str = "weekly_insight",
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Test endpoint to send a notification (for development/testing only).
    
    Args:
        user_id: User ID to send notification to
        notification_type: Type of notification ('weekly_insight' or 'self_care_nudge')
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Test notification result
    """
    # Verify user has access
    verify_user_access(str(user_id), current_user_id)
    
    service = NotificationService(db)
    
    # Use dummy UUID for test
    from uuid import uuid4
    test_id = uuid4()
    
    if notification_type == "weekly_insight":
        result = service.send_weekly_insight_notification(user_id, test_id)
    elif notification_type == "self_care_nudge":
        result = service.send_self_care_nudge_notification(user_id, test_id)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid notification type. Use 'weekly_insight' or 'self_care_nudge'"
        )
    
    return result
