"""
Processing Status Service

Centralized service for managing memory anchor processing status,
cache management, and coordination between different processing phases.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, Optional, Set
from uuid import UUID
from collections import defaultdict
import asyncio
import threading

logger = logging.getLogger(__name__)


class ProcessingStatusService:
    """
    Manages processing status and cache for memory anchors.
    Provides centralized coordination for background processing.
    """
    
    # Class-level cache for memory contexts (shared across instances)
    _memory_context_cache: Dict[str, str] = {}
    _cache_timestamps: Dict[str, datetime] = {}
    _processing_status: Dict[UUID, str] = {}  # user_id -> status
    _cache_cleanup_counter = 0
    
    # Cache settings
    CONVERSATION_TIMEOUT_MINUTES = 30
    CLEANUP_FREQUENCY = 10
    
    # Processing status constants
    STATUS_IDLE = "idle"
    STATUS_PROCESSING = "processing"
    STATUS_COMPLETED = "completed"
    STATUS_ERROR = "error"
    
    @classmethod
    def get_processing_status(cls, user_id: UUID) -> str:
        """Get current processing status for a user."""
        return cls._processing_status.get(user_id, cls.STATUS_IDLE)
    
    @classmethod
    def set_processing_status(cls, user_id: UUID, status: str) -> None:
        """Set processing status for a user."""
        cls._processing_status[user_id] = status
        logger.debug(f"User {user_id} processing status: {status}")
    
    @classmethod
    def is_processing(cls, user_id: UUID) -> bool:
        """Check if user is currently being processed."""
        return cls.get_processing_status(user_id) == cls.STATUS_PROCESSING
    
    @classmethod
    def get_cache_key(cls, user_id: UUID, conversation_id: UUID) -> str:
        """Generate cache key for memory context."""
        return f"{user_id}:{conversation_id}"
    
    @classmethod
    def is_cache_valid(cls, cache_key: str) -> bool:
        """Check if cached memory context is still valid (not expired)."""
        if cache_key not in cls._cache_timestamps:
            return False
        
        cache_time = cls._cache_timestamps[cache_key]
        timeout_threshold = datetime.utcnow() - timedelta(minutes=cls.CONVERSATION_TIMEOUT_MINUTES)
        return cache_time > timeout_threshold
    
    @classmethod
    def get_cached_memory_context(cls, user_id: UUID, conversation_id: UUID) -> Optional[str]:
        """Get cached memory context if valid, None otherwise."""
        cache_key = cls.get_cache_key(user_id, conversation_id)
        
        if cls.is_cache_valid(cache_key):
            logger.debug(f"Using cached memory context for conversation {conversation_id}")
            return cls._memory_context_cache.get(cache_key)
        
        return None
    
    @classmethod
    def cache_memory_context(cls, user_id: UUID, conversation_id: UUID, memory_context: str) -> None:
        """Cache memory context for the conversation."""
        cache_key = cls.get_cache_key(user_id, conversation_id)
        
        cls._memory_context_cache[cache_key] = memory_context
        cls._cache_timestamps[cache_key] = datetime.utcnow()
        
        logger.debug(f"Cached memory context for conversation {conversation_id}")
        
        # Periodic cleanup
        cls._cleanup_expired_cache()
    
    @classmethod
    def has_any_cached_memory_context(cls, user_id: UUID) -> bool:
        """Check if user has any valid cached memory contexts."""
        user_prefix = f"{user_id}:"
        
        for cache_key in cls._cache_timestamps:
            if cache_key.startswith(user_prefix) and cls.is_cache_valid(cache_key):
                return True
        
        return False
    
    @classmethod
    def invalidate_user_cache(cls, user_id: UUID) -> None:
        """Invalidate all cached memory contexts for a user."""
        user_prefix = f"{user_id}:"
        keys_to_remove = [
            key for key in cls._cache_timestamps.keys() 
            if key.startswith(user_prefix)
        ]
        
        for key in keys_to_remove:
            cls._cache_timestamps.pop(key, None)
            cls._memory_context_cache.pop(key, None)
        
        logger.debug(f"Invalidated {len(keys_to_remove)} cache entries for user {user_id}")
    
    @classmethod
    def _cleanup_expired_cache(cls) -> None:
        """Remove expired cache entries and trigger memory anchor processing for expired users."""
        cls._cache_cleanup_counter += 1
        
        # Run cleanup every N requests to avoid overhead
        if cls._cache_cleanup_counter % cls.CLEANUP_FREQUENCY != 0:
            return
        
        timeout_threshold = datetime.utcnow() - timedelta(minutes=cls.CONVERSATION_TIMEOUT_MINUTES)
        expired_keys = [
            key for key, timestamp in cls._cache_timestamps.items()
            if timestamp <= timeout_threshold
        ]
        
        # Extract unique user IDs from expired cache keys
        expired_user_ids = set()
        for key in expired_keys:
            try:
                user_id_str = key.split(':')[0]
                user_id = UUID(user_id_str)
                expired_user_ids.add(user_id)
            except (ValueError, IndexError) as e:
                logger.warning(f"Failed to extract user ID from cache key {key}: {e}")
        
        # Remove expired cache entries
        for key in expired_keys:
            cls._cache_timestamps.pop(key, None)
            cls._memory_context_cache.pop(key, None)
        
        if expired_keys:
            logger.debug(f"Cleaned up {len(expired_keys)} expired cache entries")
            
        # Trigger memory anchor processing for users with expired cache
        if expired_user_ids:
            logger.info(f"Triggering memory anchor processing for {len(expired_user_ids)} users with expired cache")
            cls._trigger_memory_processing_for_users(expired_user_ids)
    
    @classmethod
    def _trigger_memory_processing_for_users(cls, user_ids: Set[UUID]) -> None:
        """Trigger memory anchor processing for users in the background."""
        def process_users():
            from app.db.database import get_db
            from app.services.conversation_memory_processor import (
                process_conversation_sessions_for_user,
                has_unprocessed_conversation_sessions
            )
            
            for user_id in user_ids:
                try:
                    # Skip if already processing
                    if cls.is_processing(user_id):
                        logger.debug(f"User {user_id} already being processed, skipping cache timeout trigger")
                        continue
                        
                    # Check if user has unprocessed sessions
                    db_gen = get_db()
                    db = next(db_gen)
                    try:
                        if has_unprocessed_conversation_sessions(db, user_id):
                            logger.info(f"Cache timeout: Processing memory anchors for user {user_id}")
                            anchors_created = process_conversation_sessions_for_user(db, user_id)
                            logger.info(f"Cache timeout processing completed for user {user_id}: {anchors_created} anchors created")
                        else:
                            logger.debug(f"User {user_id} has no unprocessed sessions, skipping cache timeout processing")
                    finally:
                        db.close()
                            
                except Exception as e:
                    logger.error(f"Cache timeout processing failed for user {user_id}: {e}")
        
        # Run processing in background thread to avoid blocking cache cleanup
        thread = threading.Thread(target=process_users, daemon=True)
        thread.start()
    
    @classmethod
    def get_cache_stats(cls) -> Dict[str, int]:
        """Get cache statistics for monitoring."""
        valid_entries = sum(
            1 for key in cls._cache_timestamps.keys() 
            if cls.is_cache_valid(key)
        )
        
        return {
            "total_entries": len(cls._cache_timestamps),
            "valid_entries": valid_entries,
            "expired_entries": len(cls._cache_timestamps) - valid_entries,
            "cleanup_counter": cls._cache_cleanup_counter
        }