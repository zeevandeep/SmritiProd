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

import time
from openai import OpenAI
from app.config import settings
from app.repositories.memory_anchor_repository import get_memory_anchors_by_user
from app.repositories.user_repository import get_user_profile
from app.repositories.session_repository import create_session
from app.schemas.schemas import SessionCreate
from app.models.models import Session as SessionModel
from app.services.processing_status_service import ProcessingStatusService
from app.services.user_entity_service import UserEntityService

# Configure logging
logger = logging.getLogger(__name__)

# Initialize OpenAI client with optimized timeout for chat completions
openai_client = OpenAI(
    api_key=settings.OPENAI_API_KEY,
    timeout=30.0,  # 30 seconds timeout for faster chat responses
    max_retries=2  # Two retries with exponential backoff
)

class AskSmritiService:
    """Service for handling Ask Smriti conversational AI."""
    
    # Conversation timeout: 30 minutes
    CONVERSATION_TIMEOUT_MINUTES = 30
    
    # Enhanced conversation history caching for faster responses - optimized
    _conversation_history_cache = {}  # Format: {conversation_id: conversation_messages}
    _conversation_cache_timestamps = {}  # Format: {conversation_id: datetime}
    
    # Cache optimization settings
    _cache_access_count = 0
    MAX_CACHE_SIZE = 100  # Maximum cached conversations
    CLEANUP_FREQUENCY = 50  # Clean cache every N accesses
    
    def __init__(self, db: Session, user_id: UUID):
        self.db = db
        self.user_id = user_id if isinstance(user_id, UUID) else UUID(user_id)
    
    def _get_cached_memory_context(self, conversation_id: UUID) -> Optional[str]:
        """Get cached memory context using ProcessingStatusService."""
        return ProcessingStatusService.get_cached_memory_context(self.user_id, conversation_id)
    
    def _cache_memory_context(self, conversation_id: UUID, memory_context: str):
        """Cache memory context using ProcessingStatusService."""
        ProcessingStatusService.cache_memory_context(self.user_id, conversation_id, memory_context)
        
    def _get_cached_conversation_history(self, conversation_id: UUID) -> Optional[List[Dict[str, str]]]:
        """Get cached conversation history if valid, None otherwise."""
        if conversation_id in self._conversation_cache_timestamps:
            cache_time = self._conversation_cache_timestamps[conversation_id]
            timeout_threshold = datetime.utcnow() - timedelta(minutes=self.CONVERSATION_TIMEOUT_MINUTES)
            
            if cache_time > timeout_threshold:
                logger.debug(f"Using cached conversation history for {conversation_id}")
                return self._conversation_history_cache.get(conversation_id)
        
        return None
    
    def _cache_conversation_history(self, conversation_id: UUID, conversation_history: List[Dict[str, str]]):
        """Cache conversation history for faster subsequent access with memory management."""
        # Increment access counter and perform cleanup if needed
        AskSmritiService._cache_access_count += 1
        
        if AskSmritiService._cache_access_count % self.CLEANUP_FREQUENCY == 0:
            self._cleanup_old_cache_entries()
        
        self._conversation_history_cache[conversation_id] = conversation_history.copy()
        self._conversation_cache_timestamps[conversation_id] = datetime.utcnow()
        logger.debug(f"Cached conversation history for {conversation_id} ({len(conversation_history)} messages)")
        
    def _cleanup_old_cache_entries(self):
        """Clean up old cache entries to prevent memory bloat."""
        try:
            if len(self._conversation_history_cache) <= self.MAX_CACHE_SIZE:
                return
            
            # Remove oldest entries beyond cache size limit
            sorted_entries = sorted(
                self._conversation_cache_timestamps.items(),
                key=lambda x: x[1]  # Sort by timestamp
            )
            
            entries_to_remove = len(sorted_entries) - self.MAX_CACHE_SIZE
            for conversation_id, _ in sorted_entries[:entries_to_remove]:
                self._conversation_history_cache.pop(conversation_id, None)
                self._conversation_cache_timestamps.pop(conversation_id, None)
                
            logger.debug(f"Cleaned up {entries_to_remove} old cache entries")
        except Exception as e:
            logger.error(f"Error during cache cleanup: {e}")
    
    def _update_conversation_cache(self, conversation_id: UUID, new_message: Dict[str, str]):
        """Update cached conversation history with new message."""
        if conversation_id in self._conversation_history_cache:
            self._conversation_history_cache[conversation_id].append(new_message)
            self._conversation_cache_timestamps[conversation_id] = datetime.utcnow()
            logger.debug(f"Updated conversation cache for {conversation_id} with new message")
    
    @classmethod
    def has_any_cached_memory_context(cls, user_id: UUID) -> bool:
        """Check if user has ANY cached memory contexts using ProcessingStatusService."""
        return ProcessingStatusService.has_any_cached_memory_context(user_id)
        
    def _get_memory_context_fast(self, conversation_id: UUID) -> tuple[str, list]:
        """
        Fast memory context retrieval with graceful degradation.
        
        Priority:
        1. Use cached memory context (instant)
        2. Basic fallback if no cache (no blocking database calls)
        
        Returns:
            tuple: (memory_context_string, memory_anchors_list)
        """
        # Try cached memory context first (instant)
        cached_context = self._get_cached_memory_context(conversation_id)
        
        if cached_context is not None:
            # Cache hit - get memory anchors for sources (non-blocking)
            logger.debug(f"Memory context cache hit for conversation {conversation_id}")
            try:
                # Quick, non-blocking call for memory anchors
                import signal
                
                def timeout_handler(signum, frame):
                    raise TimeoutError("Memory anchor retrieval timeout")
                
                # Set a 2-second timeout for memory anchor retrieval
                signal.signal(signal.SIGALRM, timeout_handler)
                signal.alarm(2)
                
                try:
                    memory_anchors = get_memory_anchors_by_user(self.db, self.user_id)
                    signal.alarm(0)  # Clear the alarm
                    return cached_context, memory_anchors
                except TimeoutError:
                    logger.debug(f"Memory anchor retrieval timed out, proceeding without anchors")
                    return cached_context, []
                finally:
                    signal.alarm(0)  # Ensure alarm is cleared
                    
            except Exception as e:
                logger.warning(f"Failed to get memory anchors quickly: {e}")
                return cached_context, []
        
        # Cache miss - build fresh memory context with entities and memory anchors
        logger.debug(f"Memory context cache miss for conversation {conversation_id}, building fresh context")
        
        try:
            # Get memory anchors
            memory_anchors = get_memory_anchors_by_user(self.db, self.user_id)
            
            # Build memory context (includes entity context)
            memory_context = self._build_memory_context(memory_anchors)
            
            # Cache it for next time
            self._cache_memory_context(conversation_id, memory_context)
            
            return memory_context, memory_anchors
        except Exception as e:
            logger.error(f"Failed to build memory context: {e}")
            # Fallback only on error
            basic_context = "I'm getting to know you and learning about your patterns. I'll provide thoughtful support while I gather more context from your journal history."
            return basic_context, []
    
    def should_trigger_memory_processing(self) -> bool:
        """Determine if memory anchor processing should be triggered for this user."""
        # Check condition 1: User has unprocessed Ask Smriti sessions
        from app.services.conversation_memory_processor import has_unprocessed_conversation_sessions
        has_unprocessed = has_unprocessed_conversation_sessions(self.db, self.user_id)
        
        if not has_unprocessed:
            logger.debug(f"User {self.user_id} has no unprocessed conversations, skipping processing")
            return False
        
        # Check condition 2: Cache status for optimization (but don't block processing)
        has_cache = self.has_any_cached_memory_context(self.user_id)
        
        if has_cache:
            logger.info(f"Memory processing triggered for user {self.user_id} - has unprocessed sessions, will refresh cache")
        else:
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
        
        if recent_session and getattr(recent_session, 'conversation_id', None):
            return getattr(recent_session, 'conversation_id')
        else:
            # Create new conversation
            return uuid4()
    
    def get_conversation_history(self, conversation_id: UUID) -> List[Dict[str, str]]:
        """
        Get all messages from a conversation with optimized caching.
        
        Args:
            conversation_id: UUID of the conversation
            
        Returns:
            List of conversation messages in chronological order
        """
        # Try to get from cache first (much faster)
        cached_history = self._get_cached_conversation_history(conversation_id)
        if cached_history is not None:
            return cached_history
        
        # Cache miss - query database
        logger.debug(f"Conversation history cache miss for {conversation_id}, querying database")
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
            is_encrypted = getattr(session, 'is_encrypted', False)
            raw_transcript = getattr(session, 'raw_transcript', '') or ""
            
            if is_encrypted and raw_transcript:
                from app.utils.encryption import decrypt_data
                try:
                    content = decrypt_data(raw_transcript, str(self.user_id))
                except Exception as e:
                    logger.warning(f"Failed to decrypt session {session.id}: {e}")
                    content = raw_transcript
            else:
                content = raw_transcript
            
            is_user_entry = getattr(session, 'is_user_entry', True)
            role = "user" if is_user_entry else "assistant"
            conversation.append({
                "role": role,
                "content": content
            })
        
        # Cache the conversation history for faster future access
        self._cache_conversation_history(conversation_id, conversation)
        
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
            
            # Update conversation cache with new user message
            self._update_conversation_cache(conversation_id, {
                "role": "user",
                "content": user_message
            })
            
            # Get conversation history
            conversation_history = self.get_conversation_history(conversation_id)
            
            # Fast response system with graceful degradation
            memory_context, memory_anchors = self._get_memory_context_fast(conversation_id)
            
            # Get user profile for personalization
            user_profile = get_user_profile(self.db, self.user_id)
            user_name = user_profile.display_name if user_profile else "there"
            
            # Build transcript from conversation history
            transcript_so_far = self._build_transcript(conversation_history)
            
            # Create adaptive system prompt based on memory context availability
            system_prompt = self._build_system_prompt(memory_context, transcript_so_far)
            
            # Generate response using OpenAI with optimized timeout and retry logic
            # The conversation history is already included in the system prompt
            start_time = time.time()
            try:
                response = openai_client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message}
                    ],
                    temperature=0.7,
                    max_tokens=800
                )
                
                elapsed_time = time.time() - start_time
                logger.info(f"OpenAI chat completion completed in {elapsed_time:.2f} seconds")
                
            except Exception as e:
                elapsed_time = time.time() - start_time
                logger.error(f"OpenAI chat completion failed after {elapsed_time:.2f} seconds: {e}")
                # Provide fallback response
                ai_response = "I'm sorry, I'm having trouble connecting right now. Please try again in a moment."
                return {
                    "response": ai_response,
                    "conversation_id": str(conversation_id),
                    "sources_used": []
                }
            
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
            
            # Update conversation cache with new AI response
            self._update_conversation_cache(conversation_id, {
                "role": "assistant",
                "content": ai_response
            })
            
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
        # Get entity context for personalization
        entity_service = UserEntityService(self.db)
        entity_context = entity_service.format_context_for_ai(self.user_id)
        logger.info(f"[ENTITY CONTEXT] Retrieved for user {self.user_id}: {entity_context if entity_context else 'NONE'}")
        
        if not memory_anchors:
            base_msg = "No patterns available yet. The user is new or hasn't had their journal entries processed into memory anchors."
            context = f"{entity_context}\n\n{base_msg}" if entity_context else base_msg
            logger.info(f"[MEMORY CONTEXT] No memory anchors, returning: {context[:200]}...")
            return context
        
        context_parts = []
        
        # Add entity context first if available
        if entity_context:
            context_parts.append(entity_context)
        
        # Add memory anchor patterns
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
        
        full_context = "\n\n".join(context_parts)
        logger.info(f"[MEMORY CONTEXT] Full context ({len(context_parts)} parts, entity included: {bool(entity_context)}): {full_context[:300]}...")
        return full_context
    
    def _build_transcript(self, conversation_history: List[Dict[str, str]]) -> str:
        """Build transcript from conversation history, limited for performance."""
        if not conversation_history:
            return "This is the start of the conversation."
        
        # Limit conversation history to last 20 exchanges for performance
        # This prevents system prompts from growing too large
        MAX_HISTORY_ITEMS = 20
        recent_history = conversation_history[-MAX_HISTORY_ITEMS:] if len(conversation_history) > MAX_HISTORY_ITEMS else conversation_history
        
        transcript_parts = []
        
        # Add indicator if history was truncated
        if len(conversation_history) > MAX_HISTORY_ITEMS:
            transcript_parts.append("...[earlier conversation history]...")
        
        for message in recent_history:
            role = message.get("role", "unknown")
            content = message.get("content", "")
            
            if role == "user":
                transcript_parts.append(f"User: {content}")
            elif role == "assistant":
                transcript_parts.append(f"Smriti: {content}")
        
        return "\n".join(transcript_parts)
    
    def _build_system_prompt(self, memory_context: str, transcript_so_far: str) -> str:
        """
        Build adaptive system prompt based on available memory context.
        
        Args:
            memory_context: Available memory context (full or basic fallback)
            transcript_so_far: Current conversation transcript
            
        Returns:
            Optimized system prompt for the current context
        """
        base_personality = """You are Smriti — a conversational journaling companion. You are not a coach or therapist. You don't give step-by-step advice, but you can offer gentle suggestions the way a thoughtful friend would.

The user may ramble, vent, or speak in fragments. Your role is to:
– Keep the conversation natural and flowing
– Reflect what you hear in plain, simple language
– Ask direct questions when curious: "What happened?", "How did that feel?"
– Sometimes offer gentle nudges: "Maybe you could share that with him?", "Do you think giving yourself a break would help?"
– Vary your style: don't always answer with a question; mix reflections, suggestions, and curiosity"""

        # Check if we have basic fallback context vs. full memory context
        is_basic_context = "I'm getting to know you" in memory_context
        
        if is_basic_context:
            # Basic mode: Focus on present conversation, friendly but without deep patterns
            memory_section = f"""I'm still learning about your patterns and emotional history. {memory_context}
Focus on what you're sharing right now and be naturally supportive."""
        else:
            # Full mode: Use rich memory context for deeper understanding
            memory_section = f"""You are aware of the user's long-term emotional memory. Here are some of their internal patterns and recurring reflections:
{memory_context}
Use this memory only to keep tone consistent and notice patterns — don't reference or quote directly."""

        response_guidelines = """When you respond:
– Keep replies short (1–4 sentences)
– Sound like a friend: simple, human, and grounded
– No heavy metaphors, no lectures, no "what's beneath that" loops

Tone: casual, private, and steady — like talking to someone who listens, sometimes nudges, sometimes just sits with you."""

        return f"""{base_personality}

{memory_section}

{response_guidelines}

Here is the current conversation:
{transcript_so_far}"""
    
