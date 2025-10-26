"""
Ask Smriti API endpoints for conversational AI using memory anchors.
"""

from typing import List, Dict, Any, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse, Response
from sqlalchemy.orm import Session
from pydantic import BaseModel
import json
import io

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
    chunks: List[str] = []  # Sentence-based chunks for progressive display and TTS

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
            chunks=response.get("chunks", [response["response"]])  # Use sentence chunks or fallback to full response
        )
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate response: {str(e)}"
        )

@router.post("/chat/stream")
async def chat_with_smriti_stream(
    chat_message: ChatMessage,
    request: Request
):
    """
    Handle streaming conversational chat with Smriti using Server-Sent Events.
    Returns text word-by-word for real-time display.
    
    Note: This endpoint creates its own database session to avoid session closure
    issues with streaming responses.
    """
    try:
        # Get current user ID
        current_user_id = get_current_user_id(request)
        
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
        
        def generate_stream():
            """Generate Server-Sent Events for streaming response."""
            # Create a new database session for streaming to avoid closure issues
            from app.db.database import SessionLocal
            db = SessionLocal()
            
            try:
                # Initialize Ask Smriti service with dedicated session
                ask_smriti_service = AskSmritiService(db, UUID(current_user_id))
                
                # Stream response using memory anchors
                for chunk in ask_smriti_service.generate_response_stream(
                    user_message=chat_message.message,
                    conversation_id=conversation_id
                ):
                    # Send SSE format: data: {json}\n\n
                    yield f"data: {json.dumps(chunk)}\n\n"
                
                # Send final done event
                yield f"data: {json.dumps({'done': True})}\n\n"
                
            except Exception as e:
                import logging
                logging.error(f"Streaming error inside generator: {e}", exc_info=True)
                error_data = {"type": "error", "error": str(e)}
                yield f"data: {json.dumps(error_data)}\n\n"
            finally:
                # Close the database session when streaming completes
                db.close()
        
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
        import logging
        logging.error(f"Failed to generate streaming response: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate streaming response: {str(e)}"
        )