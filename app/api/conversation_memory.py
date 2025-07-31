"""
Conversation Memory Anchor API endpoints.
"""

from typing import Dict, Any
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.services.conversation_memory_processor import (
    process_conversation_sessions_for_user,
    process_all_conversation_sessions
)
# Create a local dependency since we don't have a centralized auth service
from fastapi import HTTPException, Cookie
from typing import Optional
from app.utils.jwt_utils import verify_access_token, verify_refresh_token

def get_current_user_id(
    smriti_access_token: Optional[str] = Cookie(None),
    smriti_refresh_token: Optional[str] = Cookie(None)
) -> UUID:
    """Extract user ID from JWT tokens in cookies."""
    # Try access token first
    if smriti_access_token:
        user_data = verify_access_token(smriti_access_token)
        if user_data:
            return UUID(user_data['sub'])
    
    # Try refresh token if access token failed
    if smriti_refresh_token:
        user_id = verify_refresh_token(smriti_refresh_token)
        if user_id:
            return UUID(user_id)
    
    raise HTTPException(
        status_code=401, 
        detail="Authentication required"
    )

router = APIRouter(prefix="/api/v1/conversation-memory", tags=["conversation-memory"])


@router.post("/process/{user_id}")
async def process_user_conversation_sessions(
    user_id: UUID,
    current_user_id: UUID = Depends(get_current_user_id),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Process unprocessed Ask Smriti sessions for a specific user to create memory anchors.
    
    Args:
        user_id: Target user UUID
        current_user_id: Current authenticated user UUID  
        db: Database session
        
    Returns:
        Dict with processing results
    """
    # Only allow users to process their own sessions
    if current_user_id != user_id:
        raise HTTPException(
            status_code=403, 
            detail="You can only process your own conversation sessions"
        )
    
    try:
        anchors_created = process_conversation_sessions_for_user(db, user_id)
        return {
            "success": True,
            "user_id": str(user_id),
            "anchors_created": anchors_created,
            "message": f"Successfully created {anchors_created} conversation memory anchors"
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to process conversation sessions: {str(e)}"
        )


@router.post("/process-all")
async def process_all_conversation_sessions_endpoint(
    current_user_id: UUID = Depends(get_current_user_id),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Process unprocessed Ask Smriti sessions for all users to create memory anchors.
    This is typically run as a batch job.
    
    Args:
        current_user_id: Current authenticated user UUID
        db: Database session
        
    Returns:
        Dict with processing results
    """
    try:
        results = process_all_conversation_sessions(db)
        return {
            "success": True,
            "users_processed": results["users_processed"],
            "total_anchors_created": results["anchors_created"],
            "message": f"Successfully processed {results['users_processed']} users and created {results['anchors_created']} conversation memory anchors"
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to process all conversation sessions: {str(e)}"
        )