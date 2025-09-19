"""
Conversation Memory Anchor API endpoints.
"""

from typing import Dict, Any
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.services.conversation_memory_processor import (
    process_conversation_sessions_for_user,
    process_all_conversation_sessions
)
from app.services.processing_status_service import ProcessingStatusService
# Create a local dependency since we don't have a centralized auth service
from fastapi import HTTPException, Cookie
from typing import Optional
from app.utils.jwt_utils import verify_access_token, verify_refresh_token

def get_current_user_id(
    smriti_access_token: Optional[str] = Cookie(None),
    smriti_refresh_token: Optional[str] = Cookie(None)
) -> UUID:
    """Extract user ID from JWT tokens in cookies."""
    # Try access token first
    if smriti_access_token:
        user_data = verify_access_token(smriti_access_token)
        if user_data:
            return UUID(user_data['sub'])
    
    # Try refresh token if access token failed
    if smriti_refresh_token:
        user_id = verify_refresh_token(smriti_refresh_token)
        if user_id:
            return UUID(user_id)
    
    raise HTTPException(
        status_code=401, 
        detail="Authentication required"
    )

router = APIRouter(prefix="/conversation-memory", tags=["conversation-memory"])


@router.get("/processing-status/{user_id}")
async def get_processing_status(
    user_id: UUID,
    current_user_id: UUID = Depends(get_current_user_id),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Get streamlined processing status for memory anchor processing.
    
    Args:
        user_id: Target user UUID
        current_user_id: Current authenticated user UUID
        db: Database session
        
    Returns:
        Dict with status information
    """
    # Only allow users to check their own status
    if current_user_id != user_id:
        raise HTTPException(
            status_code=403, 
            detail="You can only check your own processing status"
        )
    
    try:
        # Get processing status from ProcessingStatusService
        processing_status = ProcessingStatusService.get_processing_status(user_id)
        has_cache = ProcessingStatusService.has_any_cached_memory_context(user_id)
        is_processing = ProcessingStatusService.is_processing(user_id)
        
        # Check if we need processing
        from app.services.ask_smriti_service import AskSmritiService
        ask_smriti_service = AskSmritiService(db, user_id)
        should_process = ask_smriti_service.should_trigger_memory_processing()
        
        # Determine status for frontend compatibility
        if has_cache:
            status = "cache_ready"
        elif should_process:
            status = "processing_needed"
        else:
            status = "no_processing_needed"
        
        return {
            "success": True,
            "user_id": str(user_id),
            "status": status,  # Frontend expects this field name
            "processing_status": processing_status,
            "has_cached_memory": has_cache,
            "is_processing": is_processing,
            "needs_processing": should_process,  # Frontend expects this field name
            "ready_for_conversation": has_cache or not should_process
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get processing status: {str(e)}"
        )


@router.post("/process/{user_id}")
async def process_user_conversation_sessions(
    user_id: UUID,
    current_user_id: UUID = Depends(get_current_user_id),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Process unprocessed Ask Smriti sessions for a specific user to create memory anchors.
    
    Args:
        user_id: Target user UUID
        current_user_id: Current authenticated user UUID  
        db: Database session
        
    Returns:
        Dict with processing results
    """
    # Only allow users to process their own sessions
    if current_user_id != user_id:
        raise HTTPException(
            status_code=403, 
            detail="You can only process your own conversation sessions"
        )
    
    try:
        anchors_created = process_conversation_sessions_for_user(db, user_id)
        return {
            "success": True,
            "user_id": str(user_id),
            "anchors_created": anchors_created,
            "message": f"Successfully created {anchors_created} conversation memory anchors"
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to process conversation sessions: {str(e)}"
        )


@router.post("/process-all")
async def process_all_conversation_sessions_endpoint(
    current_user_id: UUID = Depends(get_current_user_id),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Process unprocessed Ask Smriti sessions for all users to create memory anchors.
    This is typically run as a batch job.
    
    Args:
        current_user_id: Current authenticated user UUID
        db: Database session
        
    Returns:
        Dict with processing results
    """
    try:
        results = process_all_conversation_sessions(db)
        return {
            "success": True,
            "users_processed": results["users_processed"],
            "total_anchors_created": results["anchors_created"],
            "message": f"Successfully processed {results['users_processed']} users and created {results['anchors_created']} conversation memory anchors"
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to process all conversation sessions: {str(e)}"
        )


@router.get("/check-processing-needed/{user_id}")
async def check_memory_processing_needed(
    user_id: UUID,
    current_user_id: UUID = Depends(get_current_user_id),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Check if memory anchor processing should be triggered for a user.
    This checks both cache status and unprocessed session availability.
    
    Args:
        user_id: Target user UUID
        current_user_id: Current authenticated user UUID
        db: Database session
        
    Returns:
        Dict with processing status and recommendations
    """
    # Only allow users to check their own status
    if current_user_id != user_id:
        raise HTTPException(
            status_code=403, 
            detail="You can only check your own processing status"
        )
    
    try:
        from app.services.ask_smriti_service import AskSmritiService
        
        # Initialize service to check processing status
        ask_smriti_service = AskSmritiService(db, user_id)
        should_process = ask_smriti_service.should_trigger_memory_processing()
        has_cache = AskSmritiService.has_any_cached_memory_context(user_id)
        
        return {
            "success": True,
            "user_id": str(user_id),
            "should_trigger_processing": should_process,
            "has_cached_memory": has_cache,
            "message": "Processing needed" if should_process else "No processing needed"
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to check processing status: {str(e)}"
        )


@router.post("/auto-process/{user_id}")
async def auto_process_user_memory(
    user_id: UUID,
    current_user_id: UUID = Depends(get_current_user_id),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Automatically process memory anchors for a user if conditions are met.
    This is triggered when user accesses Ask Smriti and has no cached memory.
    
    Args:
        user_id: Target user UUID
        current_user_id: Current authenticated user UUID
        db: Database session
        
    Returns:
        Dict with processing results
    """
    # Only allow users to process their own sessions
    if current_user_id != user_id:
        raise HTTPException(
            status_code=403, 
            detail="You can only process your own conversation sessions"
        )
    
    try:
        from app.services.ask_smriti_service import AskSmritiService
        
        # Check if processing should be triggered
        ask_smriti_service = AskSmritiService(db, user_id)
        should_process = ask_smriti_service.should_trigger_memory_processing()
        
        if not should_process:
            return {
                "success": True,
                "user_id": str(user_id),
                "anchors_created": 0,
                "message": "No processing needed - cache exists or no unprocessed sessions",
                "processing_triggered": False
            }
        
        # Trigger processing
        anchors_created = process_conversation_sessions_for_user(db, user_id)
        
        return {
            "success": True,
            "user_id": str(user_id),
            "anchors_created": anchors_created,
            "message": f"Successfully processed and created {anchors_created} conversation memory anchors",
            "processing_triggered": True
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to auto-process memory anchors: {str(e)}"
        )


@router.post("/background-process/{user_id}")
async def background_process_memory(
    user_id: UUID,
    current_user_id: UUID = Depends(get_current_user_id),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Trigger background memory processing without blocking response.
    Immediately returns, processes in background, and warms cache when complete.
    
    Args:
        user_id: Target user UUID
        current_user_id: Current authenticated user UUID
        db: Database session
        
    Returns:
        Dict with immediate status - processing happens asynchronously
    """
    # Only allow users to process their own sessions
    if current_user_id != user_id:
        raise HTTPException(
            status_code=403, 
            detail="You can only process your own conversation sessions"
        )
    
    try:
        from app.services.ask_smriti_service import AskSmritiService
        import asyncio
        
        # Quick check if processing is needed
        ask_smriti_service = AskSmritiService(db, user_id)
        should_process = ask_smriti_service.should_trigger_memory_processing()
        
        if not should_process:
            return {
                "success": True,
                "user_id": str(user_id),
                "status": "no_processing_needed",
                "message": "No background processing needed - cache exists or no unprocessed sessions"
            }
        
        # Start background processing task (non-blocking) with proper session handling
        asyncio.create_task(_background_memory_processing_task(user_id))
        
        return {
            "success": True,
            "user_id": str(user_id),
            "status": "processing_started",
            "message": "Background memory processing started - cache will be warmed when complete"
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to start background processing: {str(e)}"
        )


async def _background_memory_processing_task(user_id: UUID):
    """
    Background task for memory processing and cache warming.
    This runs asynchronously without blocking API responses.
    Uses its own DB session to avoid request-scoped session issues.
    """
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        logger.info(f"Starting background memory processing for user {user_id}")
        
        # Create a new database session for background processing
        from app.db.database import get_db
        db = next(get_db())
        
        try:
            # Process conversation sessions in a thread to avoid blocking event loop
            import asyncio
            anchors_created = await asyncio.to_thread(
                process_conversation_sessions_for_user, db, user_id
            )
            
            # Warm the memory context cache for future conversations
            await _warm_memory_context_cache(user_id, db)
            
            logger.info(f"Background processing complete for user {user_id}: {anchors_created} anchors created")
            
        finally:
            # Always close the database session
            db.close()
        
    except Exception as e:
        logger.error(f"Background memory processing failed for user {user_id}: {e}")


async def _warm_memory_context_cache(user_id: UUID, db: Session):
    """
    Warm the memory context cache by pre-loading memory anchors.
    This ensures immediate responses for future conversations.
    """
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        from app.services.ask_smriti_service import AskSmritiService
        from app.repositories.memory_anchor_repository import get_memory_anchors_by_user
        from uuid import uuid4
        
        # Create a temporary conversation ID for cache warming
        temp_conversation_id = uuid4()
        
        # Initialize service
        ask_smriti_service = AskSmritiService(db, user_id)
        
        # Get memory anchors and build context
        memory_anchors = get_memory_anchors_by_user(db, user_id)
        memory_context = ask_smriti_service._build_memory_context(memory_anchors)
        
        # Cache the memory context for immediate future use
        ask_smriti_service._cache_memory_context(temp_conversation_id, memory_context)
        
        logger.info(f"Memory context cache warmed for user {user_id}")
        
    except Exception as e:
        logger.error(f"Cache warming failed for user {user_id}: {e}")