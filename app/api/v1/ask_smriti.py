"""
Ask Smriti API endpoints for conversational AI using memory anchors.
"""

from typing import List, Dict, Any, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from pydantic import BaseModel
import json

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

@router.post("/chat/stream")
async def chat_with_smriti_stream(
    chat_message: ChatMessage,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    Handle streaming conversational chat with Smriti using Server-Sent Events.
    Returns text word-by-word for real-time display.
    """
    try:
        # Get current user ID
        current_user_id = get_current_user_id(request)
        
        # Initialize Ask Smriti service
        ask_smriti_service = AskSmritiService(db, UUID(current_user_id))
        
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
        
        async def generate_stream():
            """Generate Server-Sent Events for streaming response."""
            full_response = ""
            final_conversation_id = None
            
            try:
                # Stream response using memory anchors
                async for chunk in ask_smriti_service.generate_response_stream(
                    user_message=chat_message.message,
                    conversation_id=conversation_id
                ):
                    # Capture full response and conversation ID for storage
                    if chunk.get("type") == "complete":
                        full_response = chunk.get("full_response", "")
                        final_conversation_id = chunk.get("conversation_id")
                        
                        # Store the response in database now that streaming is done
                        if full_response and final_conversation_id:
                            from app.repositories.session_repository import create_session
                            from app.schemas.schemas import SessionCreate
                            from uuid import UUID
                            
                            smriti_session_data = SessionCreate(
                                user_id=UUID(current_user_id),
                                conversation_id=UUID(final_conversation_id),
                                duration_seconds=None,
                                raw_transcript=full_response
                            )
                            create_session(
                                db, 
                                smriti_session_data, 
                                is_user_entry=False,
                                bypass_processing=True
                            )
                            
                            # Update conversation cache
                            ask_smriti_service._update_conversation_cache(UUID(final_conversation_id), {
                                "role": "assistant",
                                "content": full_response
                            })
                    
                    # Send SSE format: data: {json}\n\n
                    yield f"data: {json.dumps(chunk)}\n\n"
                
                # Send final done event
                yield f"data: {json.dumps({'done': True})}\n\n"
                
            except Exception as e:
                import logging
                logging.error(f"Streaming error: {e}", exc_info=True)
                error_data = {"error": str(e)}
                yield f"data: {json.dumps(error_data)}\n\n"
        
        return StreamingResponse(
            generate_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",  # Disable nginx buffering
                "Connection": "keep-alive"
            }
        )
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate streaming response: {str(e)}"
        )