"""
Processing Status Service

Centralized service for managing memory anchor processing status,
cache management, and coordination between different processing phases.
Uses Redis for shared caching across multiple Gunicorn workers.
"""

import logging
import redis
import json
from datetime import datetime, timedelta
from typing import Dict, Optional, Set
from uuid import UUID
from collections import defaultdict
import threading

logger = logging.getLogger(__name__)


class ProcessingStatusService:
    """
    Manages processing status and cache for memory anchors.
    Provides centralized coordination for background processing.
    Uses Redis for shared caching across multiple workers.
    """
    
    # Redis connection (lazy initialization)
    _redis_client: Optional[redis.Redis] = None
    
    # In-memory fallback cache (per-worker, used when Redis unavailable)
    _memory_context_cache: Dict[str, str] = {}
    _cache_timestamps: Dict[str, datetime] = {}
    
    # In-memory processing status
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
    def _get_redis_client(cls) -> Optional[redis.Redis]:
        """
        Get or create Redis client connection with health check.
        Automatically reconnects if connection is stale (Replit idle/pod rotation).
        """
        # If we have a client, verify it's still alive with a ping
        if cls._redis_client is not None:
            try:
                cls._redis_client.ping()
                return cls._redis_client  # Connection is healthy
            except (redis.ConnectionError, redis.TimeoutError) as e:
                logger.warning(f"Redis connection stale, reconnecting: {e}")
                cls._redis_client = None  # Clear stale connection
        
        # Create new connection
        try:
            cls._redis_client = redis.Redis(
                host='localhost',
                port=6379,
                db=0,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
                socket_keepalive=True,  # Enable TCP keepalive
                socket_keepalive_options={},
                retry_on_timeout=True,
                health_check_interval=30  # Automatic health checks every 30s
            )
            # Test connection
            cls._redis_client.ping()
            logger.info("✅ Redis connection established")
            return cls._redis_client
        except (redis.ConnectionError, redis.TimeoutError) as e:
            logger.warning(f"Redis unavailable, using in-memory cache: {e}")
            cls._redis_client = None
            return None
    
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
        return f"smriti:memory_context:{user_id}:{conversation_id}"
    
    @classmethod
    def get_timestamp_key(cls, cache_key: str) -> str:
        """Generate timestamp key for a cache key."""
        return f"{cache_key}:timestamp"
    
    @classmethod
    def is_cache_valid(cls, cache_key: str) -> bool:
        """Check if cached memory context is still valid (not expired)."""
        redis_client = cls._get_redis_client()
        if redis_client is None:
            return False
        
        try:
            timestamp_key = cls.get_timestamp_key(cache_key)
            timestamp_str = redis_client.get(timestamp_key)
            
            if timestamp_str is None:
                return False
            
            cache_time = datetime.fromisoformat(timestamp_str)
            timeout_threshold = datetime.utcnow() - timedelta(minutes=cls.CONVERSATION_TIMEOUT_MINUTES)
            return cache_time > timeout_threshold
            
        except Exception as e:
            logger.warning(f"Error checking cache validity: {e}")
            return False
    
    @classmethod
    def get_cached_memory_context(cls, user_id: UUID, conversation_id: UUID) -> Optional[str]:
        """Get cached memory context if valid, None otherwise. Tries Redis first, falls back to in-memory."""
        cache_key = cls.get_cache_key(user_id, conversation_id)
        
        # Try Redis first
        redis_client = cls._get_redis_client()
        if redis_client is not None:
            try:
                if cls.is_cache_valid(cache_key):
                    memory_context = redis_client.get(cache_key)
                    if memory_context:
                        logger.info(f"✅ Redis cache HIT for conversation {conversation_id}")
                        return memory_context
            except (redis.ConnectionError, redis.TimeoutError) as e:
                logger.warning(f"Redis connection lost during get: {e}")
                cls._redis_client = None  # Clear stale connection
            except Exception as e:
                logger.warning(f"Redis error during get: {e}")
        
        # Fallback to in-memory cache
        if cache_key in cls._cache_timestamps:
            cache_time = cls._cache_timestamps[cache_key]
            timeout_threshold = datetime.utcnow() - timedelta(minutes=cls.CONVERSATION_TIMEOUT_MINUTES)
            if cache_time > timeout_threshold:
                memory_context = cls._memory_context_cache.get(cache_key)
                if memory_context:
                    logger.info(f"✅ In-memory cache HIT for conversation {conversation_id}")
                    return memory_context
        
        return None
    
    @classmethod
    def cache_memory_context(cls, user_id: UUID, conversation_id: UUID, memory_context: str) -> None:
        """Cache memory context in Redis and in-memory for redundancy."""
        cache_key = cls.get_cache_key(user_id, conversation_id)
        current_time = datetime.utcnow()
        
        # Always cache in-memory (per-worker fallback)
        cls._memory_context_cache[cache_key] = memory_context
        cls._cache_timestamps[cache_key] = current_time
        
        # Try to cache in Redis (shared across workers)
        redis_client = cls._get_redis_client()
        if redis_client is not None:
            timestamp_key = cls.get_timestamp_key(cache_key)
            
            try:
                # Use pipeline for atomic operations
                pipe = redis_client.pipeline()
                pipe.set(cache_key, memory_context)
                pipe.set(timestamp_key, current_time.isoformat())
                # Set expiration to auto-cleanup old entries (35 minutes to be safe)
                pipe.expire(cache_key, cls.CONVERSATION_TIMEOUT_MINUTES * 60 + 300)
                pipe.expire(timestamp_key, cls.CONVERSATION_TIMEOUT_MINUTES * 60 + 300)
                pipe.execute()
                
                logger.info(f"✅ Cached memory context in Redis for conversation {conversation_id}")
                
            except (redis.ConnectionError, redis.TimeoutError) as e:
                logger.warning(f"Redis connection lost during cache write: {e}")
                cls._redis_client = None  # Clear stale connection
            except Exception as e:
                logger.warning(f"Redis error during cache write: {e}")
        else:
            logger.debug(f"Redis unavailable, using in-memory cache for conversation {conversation_id}")
    
    @classmethod
    def has_any_cached_memory_context(cls, user_id: UUID) -> bool:
        """Check if user has any valid cached memory contexts."""
        redis_client = cls._get_redis_client()
        if redis_client is None:
            return False
        
        try:
            # Search for keys matching user pattern
            pattern = f"smriti:memory_context:{user_id}:*"
            keys = redis_client.keys(pattern)
            
            # Check if any of these keys are still valid
            for key in keys:
                if cls.is_cache_valid(key):
                    return True
                    
        except Exception as e:
            logger.warning(f"Error checking for cached contexts: {e}")
        
        return False
    
    @classmethod
    def invalidate_user_cache(cls, user_id: UUID) -> None:
        """Invalidate all cached memory contexts for a user."""
        redis_client = cls._get_redis_client()
        if redis_client is None:
            return
        
        try:
            # Find all keys for this user
            pattern = f"smriti:memory_context:{user_id}:*"
            keys = redis_client.keys(pattern)
            
            # Delete all matching keys (including timestamp keys)
            if keys:
                redis_client.delete(*keys)
                logger.info(f"Invalidated {len(keys)} Redis cache entries for user {user_id}")
                
        except Exception as e:
            logger.error(f"Error invalidating user cache: {e}")
    
    @classmethod
    def _cleanup_expired_cache(cls) -> None:
        """
        Cleanup is handled automatically by Redis TTL.
        This method is kept for compatibility but does minimal work.
        """
        cls._cache_cleanup_counter += 1
        
        # Periodic check for expired users (much less frequent with Redis)
        if cls._cache_cleanup_counter % (cls.CLEANUP_FREQUENCY * 10) != 0:
            return
        
        logger.debug("Redis auto-expires old cache entries - minimal cleanup needed")
    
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
        redis_client = cls._get_redis_client()
        if redis_client is None:
            return {
                "redis_available": False,
                "total_entries": 0,
                "valid_entries": 0,
                "expired_entries": 0,
                "cleanup_counter": cls._cache_cleanup_counter
            }
        
        try:
            # Count all memory context keys
            pattern = "smriti:memory_context:*"
            keys = redis_client.keys(pattern)
            total_entries = len([k for k in keys if not k.endswith(':timestamp')])
            
            # Count valid entries
            valid_entries = sum(
                1 for key in keys 
                if not key.endswith(':timestamp') and cls.is_cache_valid(key)
            )
            
            return {
                "redis_available": True,
                "total_entries": total_entries,
                "valid_entries": valid_entries,
                "expired_entries": total_entries - valid_entries,
                "cleanup_counter": cls._cache_cleanup_counter
            }
            
        except Exception as e:
            logger.error(f"Error getting cache stats: {e}")
            return {
                "redis_available": False,
                "error": str(e)
            }
