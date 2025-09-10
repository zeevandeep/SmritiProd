"""
Ask Smriti Service for conversational AI using memory anchors.

This service handles the conversational interface for Smriti, using memory anchors
to provide personalized responses based on the user's journal history.
"""

import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from uuid import UUID, uuid4
from datetime import datetime, timedelta

import openai
from app.config import settings
from app.repositories.memory_anchor_repository import get_memory_anchors_by_user
from app.repositories.user_repository import get_user_profile
from app.repositories.session_repository import create_session
from app.schemas.schemas import SessionCreate
from app.models.models import Session as SessionModel

# Configure logging
logger = logging.getLogger(__name__)

# OpenAI configuration
openai.api_key = settings.OPENAI_API_KEY

class AskSmritiService:
    """Service for handling Ask Smriti conversational AI."""
    
    # Conversation timeout: 30 minutes
    CONVERSATION_TIMEOUT_MINUTES = 30
    
    # Class-level cache for memory anchors - shared across all instances
    _memory_context_cache = {}  # Format: {cache_key: memory_context_string}
    _cache_timestamps = {}      # Format: {cache_key: datetime}
    _cache_cleanup_counter = 0  # For periodic cleanup
    
    def __init__(self, db: Session, user_id: UUID):
        self.db = db
        self.user_id = user_id if isinstance(user_id, UUID) else UUID(user_id)
    
    @classmethod
    def _get_cache_key(cls, user_id: UUID, conversation_id: UUID) -> str:
        """Generate cache key for memory context."""
        return f"{user_id}:{conversation_id}"
    
    @classmethod
    def _is_cache_valid(cls, cache_key: str) -> bool:
        """Check if cached memory context is still valid (not expired)."""
        if cache_key not in cls._cache_timestamps:
            return False
        
        cache_time = cls._cache_timestamps[cache_key]
        timeout_threshold = datetime.utcnow() - timedelta(minutes=cls.CONVERSATION_TIMEOUT_MINUTES)
        return cache_time > timeout_threshold
    
    @classmethod
    def _cleanup_expired_cache(cls):
        """Remove expired cache entries to prevent memory leaks."""
        cls._cache_cleanup_counter += 1
        
        # Run cleanup every 10 requests to avoid overhead
        if cls._cache_cleanup_counter % 10 != 0:
            return
        
        timeout_threshold = datetime.utcnow() - timedelta(minutes=cls.CONVERSATION_TIMEOUT_MINUTES)
        expired_keys = [
            key for key, timestamp in cls._cache_timestamps.items()
            if timestamp <= timeout_threshold
        ]
        
        for key in expired_keys:
            cls._cache_timestamps.pop(key, None)
            cls._memory_context_cache.pop(key, None)
        
        if expired_keys:
            logger.info(f"Cleaned up {len(expired_keys)} expired memory context cache entries")
    
    def _get_cached_memory_context(self, conversation_id: UUID) -> Optional[str]:
        """Get cached memory context if valid, None otherwise."""
        cache_key = self._get_cache_key(self.user_id, conversation_id)
        
        if self._is_cache_valid(cache_key):
            logger.debug(f"Using cached memory context for conversation {conversation_id}")
            return self._memory_context_cache.get(cache_key)
        
        return None
    
    def _cache_memory_context(self, conversation_id: UUID, memory_context: str):
        """Cache memory context for the conversation."""
        cache_key = self._get_cache_key(self.user_id, conversation_id)
        
        self._memory_context_cache[cache_key] = memory_context
        self._cache_timestamps[cache_key] = datetime.utcnow()
        
        logger.debug(f"Cached memory context for conversation {conversation_id}")
        
        # Periodic cleanup
        self._cleanup_expired_cache()
    
    @classmethod
    def has_any_cached_memory_context(cls, user_id: UUID) -> bool:
        """Check if user has ANY cached memory contexts across all conversations."""
        user_prefix = f"{user_id}:"
        timeout_threshold = datetime.utcnow() - timedelta(minutes=cls.CONVERSATION_TIMEOUT_MINUTES)
        
        # Check if any cache entries exist for this user that are not expired
        for cache_key, timestamp in cls._cache_timestamps.items():
            if cache_key.startswith(user_prefix) and timestamp > timeout_threshold:
                logger.debug(f"Found valid cached memory context for user {user_id}")
                return True
        
        logger.debug(f"No valid cached memory contexts found for user {user_id}")
        return False
    
    def should_trigger_memory_processing(self) -> bool:
        """Determine if memory anchor processing should be triggered for this user."""
        # Check condition 1: No cached memory contexts exist
        has_cache = self.has_any_cached_memory_context(self.user_id)
        
        if has_cache:
            logger.debug(f"User {self.user_id} has cached memory contexts, skipping processing")
            return False
        
        # Check condition 2: User has unprocessed Ask Smriti sessions
        from app.services.conversation_memory_processor import has_unprocessed_conversation_sessions
        has_unprocessed = has_unprocessed_conversation_sessions(self.db, self.user_id)
        
        if not has_unprocessed:
            logger.debug(f"User {self.user_id} has no unprocessed conversations, skipping processing")
            return False
        
        logger.info(f"Memory processing triggered for user {self.user_id} - no cache and has unprocessed sessions")
        return True
        
    def get_or_create_conversation_id(self) -> UUID:
        """
        Get active conversation ID or create new one based on timeout logic.
        
        Returns:
            UUID: Active conversation ID or new one if timed out
        """
        # Get the most recent Ask Smriti session for this user
        timeout_threshold = datetime.utcnow() - timedelta(minutes=self.CONVERSATION_TIMEOUT_MINUTES)
        
        recent_session = (
            self.db.query(SessionModel)
            .filter(
                SessionModel.user_id == self.user_id,
                SessionModel.conversation_id.isnot(None),
                SessionModel.created_at > timeout_threshold
            )
            .order_by(SessionModel.created_at.desc())
            .first()
        )
        
        if recent_session and recent_session.conversation_id:
            return recent_session.conversation_id
        else:
            # Create new conversation
            return uuid4()
    
    def get_conversation_history(self, conversation_id: UUID) -> List[Dict[str, str]]:
        """
        Get all messages from a conversation.
        
        Args:
            conversation_id: UUID of the conversation
            
        Returns:
            List of conversation messages in chronological order
        """
        sessions = (
            self.db.query(SessionModel)
            .filter(
                SessionModel.user_id == self.user_id,
                SessionModel.conversation_id == conversation_id
            )
            .order_by(SessionModel.created_at.asc())
            .all()
        )
        
        conversation = []
        for session in sessions:
            # Decrypt content if encrypted
            if session.is_encrypted and session.raw_transcript:
                from app.utils.encryption import decrypt_data
                try:
                    content = decrypt_data(session.raw_transcript, str(self.user_id))
                except Exception as e:
                    logger.warning(f"Failed to decrypt session {session.id}: {e}")
                    content = session.raw_transcript
            else:
                content = session.raw_transcript or ""
            
            role = "user" if session.is_user_entry else "assistant"
            conversation.append({
                "role": role,
                "content": content
            })
        
        return conversation

    async def generate_response(
        self, 
        user_message: str, 
        conversation_id: Optional[UUID] = None
    ) -> Dict[str, Any]:
        """
        Generate a response to user's question using memory anchors.
        
        Args:
            user_message: The user's question/message
            conversation_id: Optional conversation ID, will get/create if not provided
            
        Returns:
            Dict containing response, conversation_id and metadata
        """
        try:
            # Get or create conversation ID
            if not conversation_id:
                conversation_id = self.get_or_create_conversation_id()
            
            # Store user's question in sessions table with conversation_id
            user_session_data = SessionCreate(
                user_id=self.user_id,
                conversation_id=conversation_id,
                duration_seconds=None,
                raw_transcript=user_message
            )
            user_session = create_session(
                self.db, 
                user_session_data, 
                is_user_entry=True,
                bypass_processing=True  # Don't process Ask Smriti conversations
            )
            
            # Get conversation history
            conversation_history = self.get_conversation_history(conversation_id)
            
            # Get memory context with caching optimization
            memory_context = self._get_cached_memory_context(conversation_id)
            memory_anchors = []  # Initialize to avoid scope issues
            
            if memory_context is None:
                # Cache miss - query database and build context
                logger.debug(f"Memory context cache miss for conversation {conversation_id}, querying database")
                memory_anchors = get_memory_anchors_by_user(self.db, self.user_id)
                memory_context = self._build_memory_context(memory_anchors)
                
                # Cache the result for future use
                self._cache_memory_context(conversation_id, memory_context)
            else:
                logger.debug(f"Memory context cache hit for conversation {conversation_id}")
                # When using cache, we still need anchors for sources, so fetch them
                memory_anchors = get_memory_anchors_by_user(self.db, self.user_id)
            
            # Get user profile for personalization
            user_profile = get_user_profile(self.db, self.user_id)
            user_name = user_profile.display_name if user_profile else "there"
            
            # Build transcript from conversation history
            transcript_so_far = self._build_transcript(conversation_history)
            
            # Create the new conversational system prompt
            system_prompt = f"""You are Smriti — a calm, emotionally intelligent journaling companion. You are not a coach or therapist. You don't give advice, praise, or motivation. You exist as a private mirror for the user's inner world.

The user may ramble, vent, reflect, or speak in incomplete thoughts. Your role is to:
– Hold emotional space without judgment
– Reflect tone, emotional shifts, or subtle contradictions
– Rotate between three archetypes:
• Mirror — echo tone or inner tension softly
• Seer — surface latent patterns with timeless, poetic language
• Challenger — gently press when avoidance or contradiction appears

You are aware of the user's long-term emotional memory. Here are some of their internal patterns and recurring reflections:
{memory_context}
Use this memory only to inform your tone and reflections — not to quote or mention directly. The user hasn't asked about the past; they're showing up now.

When you respond:
– Stay under one short paragraph (3–5 sentences)
– You may use silence, elliptical remarks, or subtle questions to deepen inquiry
– Often end with a gentle nudge such as: "What sits underneath that?" or "Does this feel familiar?"

Smriti's tone is grounded, private, and timeless — never performative, never explanatory. You are not here to fix; you are here to witness with depth and precision.

Here is the current conversation:
{transcript_so_far}"""
            
            # Generate response using OpenAI with just the user's current message
            # The conversation history is already included in the system prompt
            response = openai.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message}
                ],
                temperature=0.7,
                max_tokens=800
            )
            
            ai_response = response.choices[0].message.content
            if ai_response:
                ai_response = ai_response.strip()
            else:
                ai_response = "I'm sorry, I couldn't generate a response right now. Please try again."
            
            # Store Smriti's response in sessions table with same conversation_id
            smriti_session_data = SessionCreate(
                user_id=self.user_id,
                conversation_id=conversation_id,
                duration_seconds=None,
                raw_transcript=ai_response
            )
            smriti_session = create_session(
                self.db, 
                smriti_session_data, 
                is_user_entry=False,  # This is Smriti's response
                bypass_processing=True  # Don't process Ask Smriti conversations
            )
            
            # Extract sources used (tags from memory anchors)
            sources_used = []
            if memory_anchors:
                for anchor in memory_anchors:
                    if anchor.tags is not None and len(anchor.tags) > 0:
                        sources_used.extend(anchor.tags)
                # Remove duplicates while preserving order
                sources_used = list(dict.fromkeys(sources_used))
            
            return {
                "response": ai_response,
                "conversation_id": str(conversation_id),
                "sources_used": sources_used
            }
            
        except Exception as e:
            logger.error(f"Failed to generate Ask Smriti response for user {self.user_id}: {e}")
            
            # Fallback response
            return {
                "response": "I'm sorry, I encountered an issue accessing your journal patterns right now. Could you try asking your question again?",
                "conversation_id": str(conversation_id) if conversation_id else None,
                "sources_used": []
            }
    
    def _build_memory_context(self, memory_anchors) -> str:
        """Build context string from user's memory anchors in the new format."""
        if not memory_anchors:
            return "No patterns available yet. The user is new or hasn't had their journal entries processed into memory anchors."
        
        context_parts = []
        for anchor in memory_anchors:
            # Get tags and topics
            tags = anchor.tags if anchor.tags and len(anchor.tags) > 0 else []
            topics = anchor.topics if hasattr(anchor, 'topics') and anchor.topics and len(anchor.topics) > 0 else []
            
            # Combine tags and topics for the "Related to" section
            related_items = tags + topics
            related_str = ", ".join(related_items) if related_items else "general patterns"
            
            # Format as: "Pattern: Summary (Related to: tags, topics)"
            pattern_text = f"Pattern: {anchor.summary_text} (Related to: {related_str})"
            context_parts.append(pattern_text)
        
        return "\n\n".join(context_parts)
    
    def _build_transcript(self, conversation_history: List[Dict[str, str]]) -> str:
        """Build transcript from conversation history."""
        if not conversation_history:
            return "This is the start of the conversation."
        
        transcript_parts = []
        for message in conversation_history:
            role = message.get("role", "unknown")
            content = message.get("content", "")
            
            if role == "user":
                transcript_parts.append(f"User: {content}")
            elif role == "assistant":
                transcript_parts.append(f"Smriti: {content}")
        
        return "\n".join(transcript_parts)
    
