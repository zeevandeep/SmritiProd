"""
WebSocket endpoint for OpenAI Realtime API voice conversations.
"""

import logging
import json
import asyncio
from uuid import UUID
from typing import Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, status, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.services.realtime_api_service import RealtimeAPIService
from app.utils.jwt_utils import verify_access_token, verify_refresh_token

router = APIRouter()
logger = logging.getLogger(__name__)

def get_user_id_from_token(token: Optional[str]) -> Optional[str]:
    """Extract user ID from JWT token."""
    if not token:
        return None
        
    # Try access token format
    payload = verify_access_token(token)
    if payload and isinstance(payload, dict):
        user_id = payload.get('sub')
        if user_id:
            return user_id
    
    # Try refresh token format
    user_id = verify_refresh_token(token)
    if user_id:
        return user_id
    
    return None

@router.websocket("/realtime-voice")
async def realtime_voice_websocket(
    websocket: WebSocket,
    token: str = Query(...),  # JWT token for authentication
    conversation_id: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """
    WebSocket endpoint for real-time voice conversations using OpenAI Realtime API.
    
    Query params:
    - token: JWT access or refresh token for authentication
    - conversation_id: Optional existing conversation ID to continue
    """
    
    # Authenticate user
    user_id = get_user_id_from_token(token)
    if not user_id:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Authentication failed")
        return
    
    logger.info(f"WebSocket connection attempt from user {user_id}")
    
    # Accept WebSocket connection
    await websocket.accept()
    
    # Parse conversation_id if provided
    conv_id = None
    if conversation_id:
        try:
            conv_id = UUID(conversation_id)
        except ValueError:
            await websocket.send_json({"type": "error", "message": "Invalid conversation_id"})
            await websocket.close()
            return
    
    # Initialize Realtime API service
    service = RealtimeAPIService(db, UUID(user_id), conv_id)
    service.client_ws = websocket
    
    try:
        # Connect to OpenAI Realtime API
        connected = await service.connect_to_openai()
        if not connected:
            await websocket.send_json({"type": "error", "message": "Failed to connect to OpenAI"})
            await websocket.close()
            return
        
        # Send success message to client
        await websocket.send_json({
            "type": "session.ready",
            "conversation_id": str(conv_id) if conv_id else None
        })
        
        # Create tasks for bidirectional communication
        client_to_openai_task = asyncio.create_task(
            handle_client_messages(websocket, service)
        )
        openai_to_client_task = asyncio.create_task(
            handle_openai_messages(service)
        )
        
        # Wait for either task to complete (which means disconnect)
        done, pending = await asyncio.wait(
            [client_to_openai_task, openai_to_client_task],
            return_when=asyncio.FIRST_COMPLETED
        )
        
        # Cancel remaining tasks
        for task in pending:
            task.cancel()
        
    except WebSocketDisconnect:
        logger.info(f"Client {user_id} disconnected")
    except Exception as e:
        logger.error(f"WebSocket error for user {user_id}: {e}")
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
        except:
            pass
    finally:
        await service.cleanup()
        try:
            await websocket.close()
        except:
            pass

async def handle_client_messages(websocket: WebSocket, service: RealtimeAPIService):
    """Handle messages from client and forward to OpenAI."""
    audio_chunk_count = 0
    try:
        while True:
            # Receive message from client
            data = await websocket.receive_json()
            
            event_type = data.get("type")
            
            # Forward audio data to OpenAI
            if event_type == "input_audio":
                audio_data = data.get("audio")
                if audio_data:
                    audio_chunk_count += 1
                    if audio_chunk_count % 10 == 0:
                        logger.info(f"📡 Received {audio_chunk_count} audio chunks from client ({len(audio_data)} bytes each)")
                    await service.forward_audio_to_openai(audio_data)
            
            # Handle conversation control events
            elif event_type == "input_audio_buffer.commit":
                await service.send_to_openai(data)
            
            elif event_type == "response.cancel":
                await service.send_to_openai(data)
            
            # Other control events
            elif event_type in ["conversation.item.create", "response.create"]:
                await service.send_to_openai(data)
                
    except WebSocketDisconnect:
        logger.info("Client disconnected while handling messages")
    except Exception as e:
        logger.error(f"Error handling client messages: {e}")

async def handle_openai_messages(service: RealtimeAPIService):
    """Handle messages from OpenAI and forward to client."""
    try:
        while True:
            if not service.openai_ws:
                break
                
            # Receive message from OpenAI
            message = await service.openai_ws.recv()
            event = json.loads(message)
            
            # Handle the event (this will forward relevant events to client)
            await service.handle_openai_event(event)
            
    except Exception as e:
        logger.error(f"Error handling OpenAI messages: {e}")
