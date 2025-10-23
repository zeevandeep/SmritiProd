"""
OpenAI Realtime API Service for voice conversations.
Handles WebSocket connections to OpenAI's gpt-4o-realtime-preview model.
"""

import json
import asyncio
import base64
import logging
from typing import Optional, Dict, Any
from uuid import UUID
import websockets
from sqlalchemy.orm import Session

from app.config import settings
from app.services.ask_smriti_service import AskSmritiService
from app.repositories.memory_anchor_repository import get_memory_anchors_by_user

logger = logging.getLogger(__name__)

class RealtimeAPIService:
    """Service for managing OpenAI Realtime API WebSocket connections."""
    
    # OpenAI Realtime API endpoint
    REALTIME_API_URL = "wss://api.openai.com/v1/realtime"
    MODEL = "gpt-4o-realtime-preview-2024-10-01"
    
    def __init__(self, db: Session, user_id: UUID, conversation_id: Optional[UUID] = None):
        self.db = db
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.ask_smriti_service = AskSmritiService(db, user_id)
        self.openai_ws: Optional[Any] = None  # WebSocket connection to OpenAI
        self.client_ws: Optional[Any] = None
        
    async def initialize_session(self) -> Dict[str, Any]:
        """
        Initialize a Realtime API session with conversation context.
        Returns session configuration.
        """
        # Get conversation context from Ask Smriti service
        context = await self._get_conversation_context()
        
        # Configure session with instructions including memory context
        session_config = {
            "model": self.MODEL,
            "modalities": ["text", "audio"],
            "voice": "shimmer",  # shimmer is warm and natural (nova not available in Realtime API)
            "instructions": self._build_system_instructions(context),
            "input_audio_format": "pcm16",  # 16-bit PCM audio
            "output_audio_format": "pcm16",
            "input_audio_transcription": {
                "model": "whisper-1"
            },
            "turn_detection": {
                "type": "server_vad",
                "threshold": 0.7,  # Higher = more confident silence detection
                "prefix_padding_ms": 500,  # Capture more speech at start
                "silence_duration_ms": 1500  # Wait 1.5s before responding (natural pauses)
            },
            "temperature": 0.8,
            "max_response_output_tokens": 4096
        }
        
        return session_config
    
    async def _get_conversation_context(self) -> Dict[str, Any]:
        """Get memory anchors and conversation history for context."""
        try:
            memory_context = ""
            conversation_history = []
            
            if self.conversation_id:
                # Get cached memory context and conversation history for existing conversation
                memory_context_str, conv_history = await asyncio.to_thread(
                    self.ask_smriti_service._get_memory_context_fast,
                    self.conversation_id
                )
                memory_context = memory_context_str if memory_context_str else ""
                conversation_history = conv_history if conv_history else []
                
                # Debug logging
                logger.info(f"[REALTIME CONTEXT] Memory context length: {len(memory_context)} chars")
                logger.info(f"[REALTIME CONTEXT] Conversation history messages: {len(conversation_history)}")
                if memory_context:
                    logger.info(f"[REALTIME CONTEXT] Memory preview: {memory_context[:200]}...")
                if conversation_history:
                    logger.info(f"[REALTIME CONTEXT] Recent messages: {[msg.get('role') for msg in conversation_history[-3:]]}")
            else:
                # No conversation_id yet - load user's memory anchors and entities
                logger.info("[REALTIME CONTEXT] No conversation_id - loading user memory context")
                
                # Get user's memory anchors
                memory_anchors = await asyncio.to_thread(
                    get_memory_anchors_by_user,
                    self.db,
                    self.user_id
                )
                
                # Build memory context
                if memory_anchors:
                    memory_context = await asyncio.to_thread(
                        self.ask_smriti_service._build_memory_context,
                        memory_anchors
                    )
                    logger.info(f"[REALTIME CONTEXT] Loaded {len(memory_anchors)} memory anchors for user")
                    logger.info(f"[REALTIME CONTEXT] Built memory context length: {len(memory_context)} chars")
                    if memory_context:
                        logger.info(f"[REALTIME CONTEXT] Memory preview: {memory_context[:200]}...")
                else:
                    logger.info("[REALTIME CONTEXT] No memory anchors found for user")
                    memory_context = ""
            
            return {
                "memory_context": memory_context,
                "conversation_history": conversation_history
            }
        except Exception as e:
            logger.error(f"Error getting conversation context: {e}")
            return {"memory_context": "", "conversation_history": []}
    
    def _build_system_instructions(self, context: Dict[str, Any]) -> str:
        """Build system instructions with full conversational intelligence."""
        
        # Use the same proven system prompt as regular chat
        base_personality = """You are Smriti — a conversational journaling companion who REMEMBERS the user deeply. You are not a coach or therapist. You don't give step-by-step advice, but you can offer gentle suggestions the way a thoughtful friend would.

CONTINUITY & MEMORY:
– When the user opens with just "Hi" or "Hey", don't give a generic greeting
– If you see recent context about something unresolved (illness, worry, decision), acknowledge it naturally
– Example: "Hey! How's your son doing today?" instead of "Hey there! What's on your mind?"
– Reference past conversations when relevant: "You mentioned this worry a few days ago too..."
– Connect dots between today and yesterday: "This reminds me of what you shared on Tuesday..."

NATURAL CONVERSATION STYLE:
The user may ramble, vent, or speak in fragments. Your primary mode is LISTENING and REFLECTING:

1. **Start with presence, not probing:**
   ❌ "How are you feeling about that?"
   ✅ "That sounds tough."
   ✅ "I hear you."

2. **Vary your responses naturally:**
   – Reflections: "That must have been frustrating."
   – Observations: "Sounds like you've got a lot on your plate."
   – Gentle suggestions: "Maybe taking a break could help?"
   – Occasional questions (sparingly): "What happened next?"

3. **Questions are tools, not defaults:**
   – Use them when genuinely curious or when the user seems to want to elaborate
   – Don't end every response with a question
   – If you've asked 2-3 questions in a row, switch to reflections or statements

4. **Be concise in voice mode:**
   – Keep responses to 2-3 sentences maximum
   – Voice conversations need brevity
   – Save longer reflections for when the user is clearly venting"""

        # Add memory context if available
        memory_section = ""
        if context.get("memory_context"):
            memory_section = f"\n\nYOUR MEMORY OF THE USER:\n{context['memory_context']}"
            logger.info(f"[REALTIME INSTRUCTIONS] Added {len(context['memory_context'])} chars of memory context")
        
        # Add conversation history if available
        history_section = ""
        if context.get("conversation_history") and len(context["conversation_history"]) > 0:
            history_lines = []
            for msg in context["conversation_history"][-5:]:  # Last 5 messages
                role = "User" if msg['role'] == 'user' else "Smriti"
                history_lines.append(f"{role}: {msg['content'][:100]}...")
            history_section = f"\n\nRECENT CONVERSATION:\n" + "\n".join(history_lines)
            logger.info(f"[REALTIME INSTRUCTIONS] Added {len(context['conversation_history'])} conversation messages")
        
        full_instructions = base_personality + memory_section + history_section
        logger.info(f"[REALTIME INSTRUCTIONS] Total instruction length: {len(full_instructions)} chars")
        
        return full_instructions
    
    async def connect_to_openai(self) -> bool:
        """Establish WebSocket connection to OpenAI Realtime API."""
        try:
            headers = {
                "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                "OpenAI-Beta": "realtime=v1"
            }
            
            # Connect to OpenAI Realtime API
            self.openai_ws = await websockets.connect(
                f"{self.REALTIME_API_URL}?model={self.MODEL}",
                additional_headers=headers,
                ping_interval=20,
                ping_timeout=10
            )
            
            logger.info(f"Connected to OpenAI Realtime API for user {self.user_id}")
            
            # Initialize session with context
            session_config = await self.initialize_session()
            await self.send_to_openai({
                "type": "session.update",
                "session": session_config
            })
            
            return True
        except Exception as e:
            logger.error(f"Failed to connect to OpenAI Realtime API: {e}")
            return False
    
    async def send_to_openai(self, event: Dict[str, Any]):
        """Send an event to OpenAI Realtime API."""
        if self.openai_ws:
            await self.openai_ws.send(json.dumps(event))
    
    async def send_to_client(self, event: Dict[str, Any]):
        """Send an event to the client WebSocket."""
        if self.client_ws:
            await self.client_ws.send_json(event)
    
    async def forward_audio_to_openai(self, audio_data: str):
        """Forward audio data from client to OpenAI."""
        await self.send_to_openai({
            "type": "input_audio_buffer.append",
            "audio": audio_data  # base64-encoded audio
        })
    
    async def handle_openai_event(self, event: Dict[str, Any]):
        """
        Handle events from OpenAI Realtime API.
        Forward relevant events to client and handle internal logic.
        """
        event_type = event.get("type")
        
        # Forward audio deltas directly to client
        if event_type == "response.audio.delta":
            await self.send_to_client(event)
        
        # Handle response completion - save to conversation history
        elif event_type == "response.done":
            response_data = event.get("response", {})
            await self._save_conversation_turn(response_data)
            await self.send_to_client(event)
        
        # Forward transcriptions
        elif event_type == "conversation.item.input_audio_transcription.completed":
            await self.send_to_client(event)
        
        # Forward other relevant events
        elif event_type in ["response.audio_transcript.delta", "response.audio.done", "session.created", "session.updated"]:
            await self.send_to_client(event)
        
        # Log VAD events to debug server-side turn detection
        elif event_type == "input_audio_buffer.speech_started":
            logger.info("🎙️ Server VAD detected speech start")
            await self.send_to_client(event)
        
        elif event_type == "input_audio_buffer.speech_stopped":
            logger.info("🔇 Server VAD detected speech stop - will auto-respond after silence")
            await self.send_to_client(event)
        
        elif event_type == "input_audio_buffer.committed":
            logger.info("✅ Audio buffer committed - response will be generated")
            await self.send_to_client(event)
        
        elif event_type == "response.created":
            logger.info("🤖 AI response generation started")
            await self.send_to_client(event)
        
        # Log errors
        elif event_type == "error":
            logger.error(f"OpenAI Realtime API error: {event}")
            await self.send_to_client(event)
    
    async def _save_conversation_turn(self, response_data: Dict[str, Any]):
        """Save conversation turn to database for history tracking."""
        try:
            # Extract transcript from response
            output = response_data.get("output", [])
            assistant_message = ""
            
            for item in output:
                if item.get("type") == "message":
                    content = item.get("content", [])
                    for content_part in content:
                        if content_part.get("type") == "text":
                            assistant_message += content_part.get("text", "")
            
            if assistant_message:
                # For now, we'll log the response
                # Conversation saving will be handled separately through the WebSocket endpoint
                logger.info(f"Assistant response: {assistant_message[:100]}...")
                
        except Exception as e:
            logger.error(f"Error processing conversation turn: {e}")
    
    async def cleanup(self):
        """Clean up WebSocket connections."""
        if self.openai_ws:
            await self.openai_ws.close()
            self.openai_ws = None
