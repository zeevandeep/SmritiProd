"""
Ask Smriti API endpoints for conversational AI using memory anchors.
"""

from typing import List, Dict, Any, Optional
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
    conversation_history: List[Dict[str, str]] = []

class ChatResponse(BaseModel):
    response: str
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
    Handle chat conversation with Smriti using memory anchors.
    """
    try:
        # Get current user ID
        current_user_id = get_current_user_id(request)
        
        # Initialize Ask Smriti service
        from uuid import UUID
        ask_smriti_service = AskSmritiService(db, UUID(current_user_id))
        
        # Generate response using memory anchors
        response = await ask_smriti_service.generate_response(
            user_message=chat_message.message,
            conversation_history=chat_message.conversation_history
        )
        
        return ChatResponse(
            response=response["response"],
            sources_used=response.get("sources_used", [])
        )
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate response: {str(e)}"
        )