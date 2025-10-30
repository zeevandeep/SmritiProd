"""
User Entities API routes for managing personal context extraction.

These endpoints allow users to:
- View pending entities extracted from their journal entries
- Confirm entities with categorization
- Dismiss unwanted entities
- Batch process entities via daily cron job
"""
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import distinct

from app.db.database import get_db
from app.models.models import Session as JournalSession, UserFCMToken
from app.services.entity_extraction_service import EntityExtractionService
from app.services.user_entity_service import UserEntityService
from app.services.processing_status_service import ProcessingStatusService
from app.services.notification_service import NotificationService
from app.utils.api_auth import get_current_user_from_jwt

router = APIRouter()
logger = logging.getLogger(__name__)


# Request/Response models
class ConfirmEntityRequest(BaseModel):
    """Request model for confirming an entity."""
    entity_type: str
    entity_name: Optional[str] = None  # Optional edited name


@router.get("/pending/count")
def get_pending_count(
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
) -> Dict[str, Any]:
    """
    Get count of pending entities for the current user.
    
    Returns:
        Dict with count of pending entities
    """
    service = UserEntityService(db)
    count = service.get_pending_count(UUID(current_user_id))
    
    return {
        "count": count,
        "has_pending": count > 0
    }


@router.get("/pending")
def get_pending_entities(
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
) -> Dict[str, Any]:
    """
    Get all pending entities for review.
    
    Returns:
        List of pending entities with id, name, first_seen_date
    """
    service = UserEntityService(db)
    entities = service.get_pending_entities(UUID(current_user_id))
    
    return {
        "entities": entities,
        "count": len(entities)
    }


@router.post("/{entity_id}/confirm")
def confirm_entity(
    entity_id: UUID,
    request: ConfirmEntityRequest,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
) -> Dict[str, Any]:
    """
    Confirm an entity and set its type.
    
    Args:
        entity_id: Entity ID to confirm
        request: Request body with entity_type
        
    Returns:
        Result of confirmation
    """
    service = UserEntityService(db)
    user_uuid = UUID(current_user_id)
    result = service.confirm_entity(
        entity_id,
        user_uuid,
        request.entity_type,
        entity_name=request.entity_name
    )
    
    if not result['success']:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=result.get('error', 'Entity not found')
        )
    
    # Invalidate memory context cache so updated entities are immediately available
    ProcessingStatusService.invalidate_user_cache(user_uuid)
    logger.info(f"Invalidated memory cache for user {user_uuid} after confirming entity {entity_id}")
    
    # Trigger immediate memory context rebuild for active conversations
    from app.services.ask_smriti_service import AskSmritiService
    ask_smriti_service = AskSmritiService(db, user_uuid)
    conversation_id = ask_smriti_service.get_or_create_conversation_id()
    
    # Rebuild and cache memory context with updated entities
    from app.repositories.memory_anchor_repository import get_memory_anchors_by_user
    memory_anchors = get_memory_anchors_by_user(db, user_uuid)
    new_memory_context = ask_smriti_service._build_memory_context(memory_anchors)
    ask_smriti_service._cache_memory_context(conversation_id, new_memory_context)
    logger.info(f"Rebuilt and cached memory context for conversation {conversation_id} with updated entities")
    
    return result


@router.delete("/{entity_id}")
def dismiss_entity(
    entity_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
) -> Dict[str, Any]:
    """
    Dismiss (delete) an entity.
    
    Args:
        entity_id: Entity ID to dismiss
        
    Returns:
        Result of dismissal
    """
    service = UserEntityService(db)
    user_uuid = UUID(current_user_id)
    result = service.dismiss_entity(entity_id, user_uuid)
    
    if not result['success']:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=result.get('error', 'Entity not found')
        )
    
    # Invalidate memory context cache so dismissed entities are immediately removed
    ProcessingStatusService.invalidate_user_cache(user_uuid)
    logger.info(f"Invalidated memory cache for user {user_uuid} after dismissing entity {entity_id}")
    
    # Trigger immediate memory context rebuild for active conversations
    from app.services.ask_smriti_service import AskSmritiService
    ask_smriti_service = AskSmritiService(db, user_uuid)
    conversation_id = ask_smriti_service.get_or_create_conversation_id()
    
    # Rebuild and cache memory context with updated entities
    from app.repositories.memory_anchor_repository import get_memory_anchors_by_user
    memory_anchors = get_memory_anchors_by_user(db, user_uuid)
    new_memory_context = ask_smriti_service._build_memory_context(memory_anchors)
    ask_smriti_service._cache_memory_context(conversation_id, new_memory_context)
    logger.info(f"Rebuilt and cached memory context for conversation {conversation_id} after dismissing entity")
    
    return result


@router.post("/batch-extract")
def batch_extract_entities(
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """
    Batch extract entities and send daily notifications to all users with active FCM tokens.
    
    This endpoint is designed to be called by daily cron jobs and doesn't require authentication.
    It processes all users who have registered FCM tokens (active app users).
    
    For each user:
    - Extracts entities from their last 24 hours of journaling (if any)
    - Sends entity review notification if new entities found and pending entities exist
    - Otherwise, sends journal reminder notification
    
    Returns:
        Statistics about the batch processing run
    """
    logger.info("Starting batch entity extraction and daily notifications")
    
    start_time = time.time()
    extraction_service = EntityExtractionService(db)
    
    stats = {
        'users_processed': 0,
        'total_sessions': 0,
        'total_entities_extracted': 0,
        'total_entities_saved': 0,
        'processing_time': 0,
        'errors': []
    }
    
    try:
        # Get all users with active FCM tokens
        user_ids = (
            db.query(distinct(UserFCMToken.user_id))
            .filter(UserFCMToken.is_active == True)
            .all()
        )
        
        user_ids = [uid[0] for uid in user_ids]
        logger.info(f"Found {len(user_ids)} users with active FCM tokens")
        
        # Process each user
        for user_id in user_ids:
            try:
                result = extraction_service.process_user_sessions_last_24h(user_id)
                
                # Track stats for successful processing
                if result['status'] == 'success':
                    stats['users_processed'] += 1
                    stats['total_sessions'] += result['sessions_processed']
                    stats['total_entities_extracted'] += result['entities_extracted']
                    stats['total_entities_saved'] += result['entities_saved']
                    
                    logger.info(
                        f"Processed user {user_id}: "
                        f"{result['sessions_processed']} sessions, "
                        f"{result['entities_saved']} new entities"
                    )
                elif result['status'] == 'no_sessions':
                    stats['users_processed'] += 1
                    logger.info(f"User {user_id} has no sessions in last 24h")
                
                # Send appropriate push notification for all users (whether they journaled or not)
                try:
                    notification_service = NotificationService(db)
                    entity_service = UserEntityService(db)
                    
                    # Check if user has pending entities to review
                    pending_count = entity_service.get_pending_count(user_id)
                    
                    if pending_count > 0:
                        # User has pending entities → Send entity review notification
                        notif_result = notification_service.send_entity_review_notification(
                            user_id, 
                            pending_count
                        )
                        
                        if notif_result.get('success'):
                            logger.info(
                                f"Entity review notification sent to user {user_id}: "
                                f"{pending_count} pending entities"
                            )
                        else:
                            logger.warning(
                                f"Failed to send entity review notification to user {user_id}: "
                                f"{notif_result.get('error', 'Unknown error')}"
                            )
                    else:
                        # No pending entities → Send journal reminder
                        notif_result = notification_service.send_journal_reminder_notification(user_id)
                        
                        if notif_result.get('success'):
                            logger.info(f"Journal reminder notification sent to user {user_id}")
                        else:
                            logger.warning(
                                f"Failed to send journal reminder notification to user {user_id}: "
                                f"{notif_result.get('error', 'Unknown error')}"
                            )
                            
                except Exception as notif_error:
                    logger.error(f"Error sending notification to user {user_id}: {notif_error}")
                    
            except Exception as e:
                error_msg = f"Failed to process user {user_id}: {str(e)}"
                logger.error(error_msg)
                stats['errors'].append(error_msg)
        
        stats['processing_time'] = time.time() - start_time
        
        logger.info(
            f"Batch entity extraction completed: "
            f"{stats['total_entities_saved']} entities saved for "
            f"{stats['users_processed']} users in {stats['processing_time']:.2f} seconds"
        )
        
        return {
            "success": True,
            "message": "Batch entity extraction completed",
            "statistics": stats
        }
        
    except Exception as e:
        logger.error(f"Batch entity extraction failed: {str(e)}")
        stats['processing_time'] = time.time() - start_time
        stats['errors'].append(f"Critical error: {str(e)}")
        
        return {
            "success": False,
            "message": "Batch entity extraction failed",
            "error": str(e),
            "statistics": stats
        }


@router.get("/trigger-external", response_model=Dict[str, Any])
def trigger_entity_extraction_external():
    """
    Ultra-fast trigger endpoint for external cron services.
    
    This endpoint responds immediately and triggers batch processing in the background.
    Perfect for external cron services with short timeout limits.
    
    Returns:
        Immediate success response while processing happens in background
    """
    try:
        import threading
        import requests
        import os
        
        logger.info("External trigger received for entity extraction")
        
        def background_batch_extraction():
            """Run batch extraction in background thread."""
            try:
                domain = 'http://localhost:5000'
                logger.info("Starting background entity extraction batch processing...")
                
                response = requests.post(
                    f"{domain}/api/v1/user-entities/batch-extract",
                    headers={"Content-Type": "application/json"},
                    timeout=600  # 10 minutes for batch processing
                )
                
                if response.ok:
                    result = response.json()
                    logger.info(f"Background batch extraction completed: {result.get('message', 'Success')}")
                else:
                    logger.error(f"Background batch extraction failed: {response.status_code}")
                    
            except Exception as e:
                logger.error(f"Background batch extraction error: {e}")
        
        # Start background thread
        thread = threading.Thread(target=background_batch_extraction, daemon=True)
        thread.start()
        
        # Return immediately
        return {
            "success": True,
            "message": "Entity extraction triggered successfully",
            "status": "processing_in_background"
        }
        
    except Exception as e:
        logger.error(f"Failed to trigger entity extraction: {e}")
        return {
            "success": False,
            "message": "Failed to trigger entity extraction",
            "error": str(e)
        }
