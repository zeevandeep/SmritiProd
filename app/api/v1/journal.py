"""
Journal API endpoints for direct entry saves without AI processing.
Uses same conversation_id logic as conversation mode (30-minute timeout).
"""

from typing import Dict, Any
from uuid import UUID
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.db.database import get_db
from fastapi import Request
from app.utils.jwt_utils import verify_access_token, verify_refresh_token
from app.schemas.schemas import SessionCreate
from app.repositories.session_repository import create_session
from app.services.ask_smriti_service import AskSmritiService

router = APIRouter()

# Configure logging
logger = logging.getLogger(__name__)

class JournalEntry(BaseModel):
    content: str

class JournalResponse(BaseModel):
    success: bool
    message: str
    session_id: str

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

@router.post("/save-entry", response_model=JournalResponse)
async def save_journal_entry(
    journal_entry: JournalEntry,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Save journal entry directly to sessions table without AI processing.
    """
    try:
        # Get current user ID
        current_user_id = get_current_user_id(request)
        
        # Initialize AskSmritiService to generate conversation_id using same logic as conversation mode
        ask_smriti_service = AskSmritiService(db, UUID(current_user_id))
        conversation_id = ask_smriti_service.get_or_create_conversation_id()
        
        logger.info(f"Journal entry: user_id={current_user_id}, conversation_id={conversation_id}, content_length={len(journal_entry.content)}")
        
        # Create session data for journal entry with conversation_id (30-minute timeout logic)
        session_data = SessionCreate(
            user_id=UUID(current_user_id),
            conversation_id=conversation_id,  # Use same conversation_id logic as conversation mode
            duration_seconds=None,
            raw_transcript=journal_entry.content
        )
        
        # Save to database with bypass_processing=True (no AI processing)
        session = create_session(
            db, 
            session_data, 
            is_user_entry=True,
            bypass_processing=True  # Skip all AI processing for journal entries
        )
        
        return JournalResponse(
            success=True,
            message="Journal entry saved successfully",
            session_id=str(session.id)
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions (auth issues)
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save journal entry: {str(e)}"
        )