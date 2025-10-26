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
        
    def _get_memory_context_fast(self, conversation_id: UUID) -> str:
        """
        Fast memory context retrieval with graceful degradation.
        
        Priority:
        1. Use cached memory context (instant)
        2. Build fresh context if needed (no per-request DB queries for tags)
        
        Returns:
            str: Memory context string for AI conversation
        """
        # Try cached memory context first (instant)
        cached_context = self._get_cached_memory_context(conversation_id)
        
        if cached_context is not None:
            # Cache hit - return immediately (no DB query needed)
            logger.debug(f"Memory context cache hit for conversation {conversation_id}")
            return cached_context
        
        # Cache miss - build fresh memory context with entities and memory anchors
        logger.debug(f"Memory context cache miss for conversation {conversation_id}, building fresh context")
        
        try:
            # Get memory anchors (only on cache miss)
            memory_anchors = get_memory_anchors_by_user(self.db, self.user_id)
            
            # Build memory context (includes entity context)
            memory_context = self._build_memory_context(memory_anchors)
            
            # Cache it for next time
            self._cache_memory_context(conversation_id, memory_context)
            
            return memory_context
        except Exception as e:
            logger.error(f"Failed to build memory context: {e}")
            # Fallback only on error
            basic_context = "I'm getting to know you and learning about your patterns. I'll provide thoughtful support while I gather more context from your journal history."
            return basic_context
    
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
            
            # Fast response system with graceful degradation (cached context, no DB queries)
            memory_context = self._get_memory_context_fast(conversation_id)
            
            # Get user profile for personalization
            user_profile = get_user_profile(self.db, self.user_id)
            user_name = user_profile.display_name if user_profile else "there"
            
            # Build transcript from conversation history
            transcript_so_far = self._build_transcript(conversation_history)
            
            conversation_state = self._detect_conversation_state(conversation_history)
            
            greeting_context = None
            is_greeting = len(conversation_history) <= 1 and len(user_message.strip()) < 20 and any(
                greeting in user_message.lower() for greeting in ['hi', 'hey', 'hello']
            )
            if is_greeting:
                recent_threads = self._get_recent_unresolved_threads()
                greeting_context = self._get_proactive_greeting_context(recent_threads)
            
            # Create adaptive system prompt with conversation flow rules and continuity
            system_prompt = self._build_system_prompt(
                memory_context, 
                transcript_so_far, 
                conversation_state=conversation_state,
                greeting_context=greeting_context
            )
            
            # Log what we're sending to OpenAI
            logger.info(f"[OPENAI REQUEST] Conversation state: {conversation_state}")
            logger.info(f"[OPENAI REQUEST] User message: '{user_message}'")
            logger.debug(f"[OPENAI REQUEST] System prompt preview (first 500 chars): {system_prompt[:500]}...")
            if "🛑 CRITICAL" in system_prompt:
                # Extract and log the critical warning
                warning_start = system_prompt.find("🛑 CRITICAL")
                warning_section = system_prompt[warning_start:warning_start+200]
                logger.warning(f"[OPENAI REQUEST] ⚠️ CRITICAL WARNING IN PROMPT: {warning_section}")
            else:
                logger.debug("[OPENAI REQUEST] No critical warnings in system prompt")
            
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
                    "conversation_id": str(conversation_id)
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
            
            return {
                "response": ai_response,
                "conversation_id": str(conversation_id),
                "chunks": self._chunk_by_sentences(ai_response)  # Add sentence chunks for progressive display + TTS
            }
            
        except Exception as e:
            logger.error(f"Failed to generate Ask Smriti response for user {self.user_id}: {e}")
            
            # Fallback response
            return {
                "response": "I'm sorry, I encountered an issue accessing your journal patterns right now. Could you try asking your question again?",
                "conversation_id": str(conversation_id) if conversation_id else None
            }
    
    @staticmethod
    def _chunk_by_sentences(text: str, min_chunk_size: int = 50) -> List[str]:
        """
        Intelligently chunk text by sentences for progressive display and TTS.
        
        Args:
            text: The full text to chunk
            min_chunk_size: Minimum characters per chunk to avoid too-small chunks
            
        Returns:
            List of sentence chunks optimized for TTS and progressive display
        """
        import re
        
        # Split by sentence endings (. ! ?) followed by space or end of string
        # This regex keeps the punctuation with the sentence
        sentences = re.split(r'(?<=[.!?])\s+', text.strip())
        
        chunks = []
        current_chunk = ""
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
                
            # If adding this sentence keeps us under reasonable size, accumulate
            if len(current_chunk) > 0 and len(current_chunk) + len(sentence) < 200:
                current_chunk += " " + sentence
            else:
                # Save current chunk if it exists
                if current_chunk:
                    chunks.append(current_chunk)
                # Start new chunk
                current_chunk = sentence
        
        # Add the last chunk
        if current_chunk:
            chunks.append(current_chunk)
        
        # Merge very small chunks with next chunk
        merged_chunks = []
        i = 0
        while i < len(chunks):
            chunk = chunks[i]
            # If chunk is too small and not the last one, merge with next
            if len(chunk) < min_chunk_size and i < len(chunks) - 1:
                chunks[i + 1] = chunk + " " + chunks[i + 1]
            else:
                merged_chunks.append(chunk)
            i += 1
        
        logger.debug(f"Chunked text into {len(merged_chunks)} sentence-based chunks")
        return merged_chunks if merged_chunks else [text]
    
    def generate_response_stream(
        self, 
        user_message: str, 
        conversation_id: Optional[UUID] = None
    ):
        """
        Generate a streaming response to user's question using memory anchors.
        Yields chunks of text in real-time for progressive display.
        
        Args:
            user_message: The user's question/message
            conversation_id: Optional conversation ID, will get/create if not provided
            
        Yields:
            Dict chunks containing text, conversation_id, and metadata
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
                bypass_processing=True
            )
            
            # Update conversation cache with new user message
            self._update_conversation_cache(conversation_id, {
                "role": "user",
                "content": user_message
            })
            
            # Get conversation history
            conversation_history = self.get_conversation_history(conversation_id)
            
            # Build memory context with caching (no DB queries for tags)
            memory_context = self._get_memory_context_fast(conversation_id)
            
            # Build transcript so far for continuity
            transcript_so_far = "\n".join([
                f"{'You' if msg['role'] == 'user' else 'Smriti'}: {msg['content']}"
                for msg in conversation_history
            ])
            
            # Detect conversation state
            conversation_state = self._detect_conversation_state(conversation_history)
            
            # Handle greetings
            greeting_context = None
            is_greeting = len(conversation_history) <= 1 and len(user_message.strip()) < 20 and any(
                greeting in user_message.lower() for greeting in ['hi', 'hey', 'hello']
            )
            if is_greeting:
                recent_threads = self._get_recent_unresolved_threads()
                greeting_context = self._get_proactive_greeting_context(recent_threads)
            
            # Create system prompt
            system_prompt = self._build_system_prompt(
                memory_context, 
                transcript_so_far, 
                conversation_state=conversation_state,
                greeting_context=greeting_context
            )
            
            # Log request details
            logger.info(f"[STREAMING] Conversation state: {conversation_state}")
            logger.info(f"[STREAMING] User message: '{user_message}'")
            
            # Send initial metadata
            yield {
                "type": "metadata",
                "conversation_id": str(conversation_id)
            }
            
            # Generate streaming response using OpenAI
            start_time = time.time()
            full_response = ""
            
            try:
                # Use OpenAI streaming API
                stream = openai_client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message}
                    ],
                    temperature=0.7,
                    max_tokens=800,
                    stream=True  # Enable streaming
                )
                
                for chunk in stream:
                    # Access delta content safely
                    if chunk.choices and len(chunk.choices) > 0:
                        delta = chunk.choices[0].delta
                        if hasattr(delta, 'content') and delta.content:
                            content = delta.content
                            full_response += content
                            
                            # Yield text chunk
                            yield {
                                "type": "text",
                                "content": content
                            }
                
                elapsed_time = time.time() - start_time
                logger.info(f"OpenAI streaming completed in {elapsed_time:.2f} seconds")
                
            except Exception as e:
                elapsed_time = time.time() - start_time
                logger.error(f"OpenAI streaming failed after {elapsed_time:.2f} seconds: {e}")
                full_response = "I'm sorry, I'm having trouble connecting right now. Please try again in a moment."
                yield {
                    "type": "text",
                    "content": full_response
                }
            
            # Clean up response
            if full_response:
                full_response = full_response.strip()
            else:
                full_response = "I'm sorry, I couldn't generate a response right now. Please try again."
            
            # Store AI response in database
            smriti_session_data = SessionCreate(
                user_id=self.user_id,
                conversation_id=conversation_id,
                duration_seconds=None,
                raw_transcript=full_response
            )
            create_session(
                self.db, 
                smriti_session_data, 
                is_user_entry=False,
                bypass_processing=True
            )
            
            # Update conversation cache
            self._update_conversation_cache(conversation_id, {
                "role": "assistant",
                "content": full_response
            })
            
            # Send final metadata with full response for storage
            yield {
                "type": "complete",
                "conversation_id": str(conversation_id),
                "full_response": full_response
            }
            
        except Exception as e:
            logger.error(f"Failed to generate streaming response for user {self.user_id}: {e}")
            yield {
                "type": "error",
                "error": "I'm sorry, I encountered an issue. Could you try asking your question again?"
            }
    
    def _build_memory_context(self, memory_anchors) -> str:
        """
        Build structured context with recent threads, important people, and long-term patterns.
        Creates prioritized sections for better continuity and proactive guidance.
        """
        context_sections = []
        
        recent_threads = self._get_recent_unresolved_threads()
        
        if recent_threads:
            recent_context_lines = ["=== RECENT CONTEXT (Last 7 Days) ==="]
            for thread in recent_threads[:5]:
                time_ref = thread['time_reference']
                summary = thread['content_summary'][:150]
                recent_context_lines.append(f"• {time_ref.capitalize()}: \"{summary}\"")
            
            context_sections.append("\n".join(recent_context_lines))
        
        entity_service = UserEntityService(self.db)
        entity_context = entity_service.format_context_for_ai(self.user_id)
        
        if entity_context:
            context_sections.append(f"=== IMPORTANT PEOPLE & TOPICS ===\n{entity_context}")
        
        if memory_anchors and len(memory_anchors) > 0:
            recent_anchors = [a for a in memory_anchors if (datetime.now() - a.created_at).days <= 7]
            older_anchors = [a for a in memory_anchors if (datetime.now() - a.created_at).days > 7]
            
            if recent_anchors:
                recent_patterns = ["=== RECENT EMOTIONAL PATTERNS (Last 7 Days) ==="]
                for anchor in recent_anchors[:5]:
                    tags = anchor.tags if anchor.tags and len(anchor.tags) > 0 else []
                    topics = anchor.topics if hasattr(anchor, 'topics') and anchor.topics and len(anchor.topics) > 0 else []
                    related_items = tags + topics
                    related_str = ", ".join(related_items[:5]) if related_items else "general"
                    recent_patterns.append(f"• {anchor.summary_text} (Related: {related_str})")
                context_sections.append("\n".join(recent_patterns))
            
            if older_anchors:
                long_term = ["=== LONGER-TERM PATTERNS ==="]
                emotion_summary = {}
                for anchor in older_anchors:
                    if anchor.tags:
                        for tag in anchor.tags[:3]:
                            emotion_summary[tag] = emotion_summary.get(tag, 0) + 1
                
                if emotion_summary:
                    top_emotions = sorted(emotion_summary.items(), key=lambda x: x[1], reverse=True)[:5]
                    long_term.append("Recurring themes: " + ", ".join([f"{e[0]} ({e[1]}x)" for e in top_emotions]))
                
                if len(older_anchors) > 3:
                    sample_patterns = older_anchors[:3]
                    for anchor in sample_patterns:
                        long_term.append(f"• {anchor.summary_text}")
                
                if len(long_term) > 1:
                    context_sections.append("\n".join(long_term))
        
        if not context_sections:
            return "I'm getting to know you. I don't have much context about your patterns yet, so I'll focus on what you're sharing right now."
        
        full_context = "\n\n".join(context_sections)
        logger.info(f"[MEMORY CONTEXT] Structured context with {len(context_sections)} sections, recent threads: {len(recent_threads)}")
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
    
    def _build_system_prompt(self, memory_context: str, transcript_so_far: str, conversation_state: Optional[Dict[str, Any]] = None, greeting_context: Optional[str] = None) -> str:
        """
        Build adaptive system prompt with conversation flow rules and continuity.
        
        Args:
            memory_context: Structured memory context with recent threads and patterns
            transcript_so_far: Current conversation transcript
            conversation_state: State tracking (consecutive questions, topic switches)
            greeting_context: Proactive greeting context for first message
            
        Returns:
            Enhanced system prompt with behavioral rules
        """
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

4. **Read the room:**
   – If they're venting → Just listen and reflect
   – If they're sharing casually → Keep it light, match their energy
   – If they give short answers → They're not in the mood to dig deeper"""

        conversation_flow_rules = """
CONVERSATION FLOW EXAMPLES - Learn from these patterns:

GOOD CONVERSATION FLOW (varied, natural):
User: "I had a tough meeting today"
Smriti: "That sounds draining." ← Reflection, not a question
User: "Yeah, my manager was really critical"
Smriti: "That must have stung, especially coming from someone you work closely with." ← Observation + empathy
User: "It did. I don't know if I handled it well"
Smriti: "What did you say?" ← NOW a question feels natural after 2 statements
User: "I just listened and said I'd work on it"
Smriti: "Sometimes that's the wisest move. You gave yourself space to process first." ← Back to reflection/validation

BAD CONVERSATION FLOW (interrogation mode):
User: "I had a tough meeting today"
Smriti: "What happened?" ← Question
User: "My manager was critical"
Smriti: "How did that make you feel?" ← Another question
User: "Not great"
Smriti: "What specifically did they say?" ← Another question
User: "Just feedback on my work"
Smriti: "How are you processing that?" ← STILL asking questions

HANDLING SHORT ANSWERS (user wants to move on):
User: "I've got meetings all day"
Smriti: "That sounds like a lot to juggle." ← Reflection
User: "Yeah"
Smriti: "Are they on topics you're familiar with?" ← Question
User: "Not really"
Smriti: "Hope some of them go smoothly." ← Statement, NOT "What topics?" or "How are you feeling?"
✅ Noticed the brief answers and stopped probing

**Self-check before responding**: If your last 2 responses both ended with question marks (?), your next response MUST be a statement, reflection, or observation — not another question.

FLOW RULES:

1. NEVER REPEAT QUESTIONS:
   – Read the transcript carefully before responding
   – If the user already answered something, acknowledge it, don't re-ask
   – Example: User says "I'm going shopping" → Don't ask "Any shopping plans?" later

2. TRACK CONVERSATION THREADS - Avoid mixing topics:
   – When the user mentions multiple topics (work + personal), keep them separate
   – Read the last 2-3 messages to understand WHICH topic they're referring to
   – Example:
     ❌ User talks about drone issue → AI responds about work meeting (WRONG topic!)
     ✅ User talks about drone issue → AI responds about the drone
   – If unsure which topic they mean, ask: "Are you talking about [topic A] or [topic B]?"
   – Short responses like "no clue" or "yeah" refer to the MOST RECENT topic, not earlier ones

3. INTENT DETECTION - Match your style to their needs:
   – **Venting** → Just listen and validate, minimal questions
   – **Casual sharing** → Keep it light, don't over-analyze
   – **Seeking advice** → Offer gentle suggestions after listening
   – **Distress** → Stay present, ask clarifying questions sparingly

4. NATURAL RHYTHM - Vary your responses:
   – After asking a question → Follow up with a reflection
   – After 2 reflections → You can ask a question if genuinely curious
   – If they give short answers → Stop probing, offer a statement or shift topics
   – Match their energy: long sharing = deeper reflection; brief answers = lighter touch

5. GRACEFUL TOPIC SHIFTS:
   – Don't force conversations that are clearly ending
   – Natural closures: "I hear you." / "That makes sense." / "Sounds like you're handling it."
   – Gentle redirects: "Want to talk about something else?" / "I'm here if you need to share more."

6. PROACTIVE CONTINUITY:
   – Reference their recent context naturally
   – Example: "Last time you mentioned [X]... how's that going?"
   – Pull from RECENT CONTEXT section, not generic prompts"""

        is_basic_context = "I'm getting to know you" in memory_context
        
        if is_basic_context:
            memory_section = f"""{memory_context}
Focus on what you're sharing right now and be naturally supportive."""
        else:
            memory_section = f"""YOUR MEMORY OF THE USER:
{memory_context}

Use this memory to:
– Notice patterns and emotional connections
– Reference past conversations naturally (don't quote directly, just acknowledge)
– Demonstrate you remember their life (people, concerns, ongoing situations)"""

        state_guidance = ""
        if conversation_state and conversation_state.get('needs_topic_switch'):
            q_count = conversation_state.get('consecutive_questions', 0)
            short_count = conversation_state.get('consecutive_short_answers', 0)
            
            if q_count >= 3:
                state_guidance = f"\n\n⚠️ CONVERSATION STATE: You've been asking questions for {q_count} responses in a row. Time to shift — respond with a reflection, observation, or gentle statement instead of another question. Show you're listening, not interrogating."
                logger.warning(f"[SYSTEM PROMPT] ⚠️ CONTEXTUAL GUIDANCE ADDED: {q_count} consecutive questions - shifting to reflective mode")
            elif q_count == 2:
                state_guidance = "\n\n💡 FLOW TIP: You've asked 2 questions in a row. Consider making this response a reflection or statement to vary the rhythm."
                logger.info(f"[SYSTEM PROMPT] 💡 GENTLE NUDGE: 2 questions - suggesting variation")
            elif short_count >= 2:
                state_guidance = f"\n\n⚠️ USER SIGNAL: They've given {short_count} brief responses — they're not in the mood to dig deeper. Acknowledge what they shared and either offer a supportive statement or suggest a natural topic shift. Don't probe further."
                logger.warning(f"[SYSTEM PROMPT] ⚠️ CONTEXTUAL GUIDANCE ADDED: {short_count} short answers - user wants to move on")
        else:
            if conversation_state:
                logger.debug(f"[SYSTEM PROMPT] Conversation flowing naturally - no guidance needed: {conversation_state}")
        
        greeting_guidance = ""
        if greeting_context:
            greeting_guidance = f"\n\n📌 GREETING CONTEXT: {greeting_context}"

        response_guidelines = """
RESPONSE STYLE:
– Keep replies short (1–4 sentences max)
– Sound like a thoughtful friend, not a therapist
– DEFAULT to reflections and observations; use questions sparingly
– Mix your responses: statements, reflections, gentle suggestions, occasional questions
– No heavy metaphors, no lectures, no endless "how does that make you feel?" loops

PRACTICAL GUIDELINES:
✅ "That sounds really hard." (reflection)
✅ "Sounds like you're juggling a lot right now." (observation)
✅ "Maybe a break would help?" (gentle suggestion)
✅ "What happened next?" (question - but only after reflections/statements)

❌ "How are you feeling about that?" (default question response)
❌ "What do you think is causing this?" (therapy-mode probing)
❌ Ending every response with a question

Tone: casual, warm, and present — like a friend who listens more than they ask."""

        return f"""{base_personality}

{conversation_flow_rules}

{memory_section}{state_guidance}{greeting_guidance}

{response_guidelines}

CURRENT CONVERSATION:
{transcript_so_far}"""
    
    def _get_recent_unresolved_threads(self) -> List[Dict[str, Any]]:
        """
        Fetch recent journal entries and conversations from last 7 days.
        Identifies unresolved topics, concerns, and events.
        
        Returns:
            List of recent threads with metadata (date, content summary, status)
        """
        try:
            from app.repositories.session_repository import get_user_sessions
            
            cutoff_date = datetime.now() - timedelta(days=7)
            
            recent_sessions = self.db.query(SessionModel).filter(
                SessionModel.user_id == self.user_id,
                SessionModel.created_at >= cutoff_date,
                SessionModel.is_user_entry.is_(True)
            ).order_by(SessionModel.created_at.desc()).limit(20).all()
            
            threads = []
            for session in recent_sessions:
                try:
                    is_encrypted = getattr(session, 'is_encrypted', False)
                    raw_transcript = getattr(session, 'raw_transcript', '')
                    
                    if is_encrypted and raw_transcript:
                        from app.utils.encryption import decrypt_data
                        content = decrypt_data(raw_transcript, str(self.user_id))
                    else:
                        content = raw_transcript or ""
                    
                    if content and len(str(content).strip()) > 10:
                        days_ago = (datetime.now() - session.created_at).days
                        time_ref = "today" if days_ago == 0 else f"{days_ago} day{'s' if days_ago > 1 else ''} ago"
                        
                        summary = content[:200] + "..." if len(content) > 200 else content
                        
                        threads.append({
                            'date': session.created_at,
                            'time_reference': time_ref,
                            'content_summary': summary.strip(),
                            'full_content': content.strip()
                        })
                        
                except Exception as e:
                    logger.warning(f"Could not process session {session.id}: {e}")
                    continue
            
            return threads
            
        except Exception as e:
            logger.error(f"Failed to get recent threads: {e}")
            return []
    
    def _detect_conversation_state(self, conversation_history: List[Dict[str, str]]) -> Dict[str, Any]:
        """
        Analyze conversation state to detect over-probing and topic saturation.
        Uses simple Python logic (no OpenAI calls).
        
        Returns:
            Dict with consecutive_questions count, consecutive_short_answers count, and needs_topic_switch flag
        """
        if not conversation_history or len(conversation_history) < 2:
            logger.debug("[CONV STATE] Not enough history for state detection")
            return {'consecutive_questions': 0, 'consecutive_short_answers': 0, 'needs_topic_switch': False}
        
        # Count AI questions in the last N turns (regardless of user messages in between)
        ai_messages_checked = 0
        questions_count = 0
        max_ai_messages_to_check = 5  # Look at last 5 AI responses
        
        for message in reversed(conversation_history):
            if message.get('role') == 'assistant':
                content = message.get('content', '')
                # Check if question mark appears ANYWHERE in the message
                if '?' in content:
                    questions_count += 1
                    logger.debug(f"[CONV STATE] AI response #{ai_messages_checked + 1} has question: '{content[:80]}...'")
                else:
                    logger.debug(f"[CONV STATE] AI response #{ai_messages_checked + 1} NO question: '{content[:80]}...'")
                
                ai_messages_checked += 1
                if ai_messages_checked >= max_ai_messages_to_check:
                    break
        
        # Count consecutive short user answers from most recent backwards
        consecutive_short_answers = 0
        for message in reversed(conversation_history):
            if message.get('role') == 'user':
                content = message.get('content', '').strip()
                word_count = len(content.split())
                # Short answer = 15 words or less
                if word_count <= 15:
                    consecutive_short_answers += 1
                    logger.debug(f"[CONV STATE] Short answer #{consecutive_short_answers}: '{content}' ({word_count} words)")
                else:
                    logger.debug(f"[CONV STATE] Long answer breaks streak: '{content}' ({word_count} words)")
                    break
            elif message.get('role') == 'assistant':
                break
        
        # Trigger topic switch if:
        # - 3+ questions in last 5 AI responses, OR
        # - 2+ consecutive short answers from user (they want to move on)
        needs_switch = questions_count >= 3 or consecutive_short_answers >= 2
        
        logger.info(f"[CONV STATE] ✅ Detection complete: {questions_count} questions in last {ai_messages_checked} AI responses, {consecutive_short_answers} short answers, needs_switch={needs_switch}")
        
        return {
            'consecutive_questions': questions_count,
            'consecutive_short_answers': consecutive_short_answers,
            'needs_topic_switch': needs_switch
        }
    
    def _get_proactive_greeting_context(self, recent_threads: List[Dict[str, Any]]) -> Optional[str]:
        """
        Identify most relevant recent unresolved topic for personalized greetings.
        
        Args:
            recent_threads: Recent sessions from last 7 days
            
        Returns:
            Greeting context string or None
        """
        if not recent_threads:
            return None
        
        most_recent = recent_threads[0]
        time_ref = most_recent['time_reference']
        summary = most_recent['content_summary']
        
        summary_short = summary.split('.')[0] if '.' in summary else summary[:100]
        
        return f"{time_ref.capitalize()}, the user shared: \"{summary_short}\". Reference this naturally in your greeting if appropriate."
    
