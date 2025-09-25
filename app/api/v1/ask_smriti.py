"""
Ask Smriti API endpoints for conversational AI using memory anchors.
"""

from typing import List, Dict, Any, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.db.database import get_db
from fastapi import Request
from app.utils.jwt_utils import verify_access_token, verify_refresh_token
from app.services.ask_smriti_service import AskSmritiService

router = APIRouter()

class ChatMessage(BaseModel):
    message: str
    conversation_id: Optional[str] = None

class ChatResponse(BaseModel):
    response: str
    conversation_id: str
    sources_used: Optional[List[str]] = None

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

@router.post("/chat", response_model=ChatResponse)
async def chat_with_smriti(
    chat_message: ChatMessage,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Handle conversational chat with Smriti using memory anchors and conversation tracking.
    """
    try:
        # Get current user ID
        current_user_id = get_current_user_id(request)
        
        # Initialize Ask Smriti service
        ask_smriti_service = AskSmritiService(db, UUID(current_user_id))
        
        # Manual memory processing trigger (backup for auto-processing)
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            if ask_smriti_service.should_trigger_memory_processing():
                from app.services.conversation_memory_processor import process_conversation_sessions_for_user
                logger.info(f"Manual trigger: Starting memory anchor processing for user {current_user_id}")
                
                # Run processing in background
                anchors_created = process_conversation_sessions_for_user(db, UUID(current_user_id))
                logger.info(f"Manual trigger: Created {anchors_created} memory anchors for user {current_user_id}")
        except Exception as e:
            # Don't block conversation if memory processing fails
            logger.error(f"Manual memory processing failed for user {current_user_id}: {e}")
        
        # Convert conversation_id to UUID if provided
        conversation_id = None
        if chat_message.conversation_id:
            try:
                conversation_id = UUID(chat_message.conversation_id)
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid conversation_id format"
                )
        
        # Generate response using memory anchors and conversation tracking
        response = await ask_smriti_service.generate_response(
            user_message=chat_message.message,
            conversation_id=conversation_id
        )
        
        return ChatResponse(
            response=response["response"],
            conversation_id=response["conversation_id"],
            sources_used=response.get("sources_used", [])
        )
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate response: {str(e)}"
        )