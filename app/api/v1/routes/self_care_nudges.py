"""
Self-care nudges management routes for API v1.
"""
from typing import List, Dict, Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.services.self_care_nudges_service import SelfCareNudgesService
from app.utils.api_auth import get_current_user_from_jwt, verify_user_access

router = APIRouter()


@router.get("/current/{user_id}", response_model=Optional[Dict[str, Any]])
def get_current_week_nudges(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Get self-care nudges for the current week.
    
    Args:
        user_id: ID of the user
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Nudges data with nudges array and weekly_theme, or null if none exist
        
    Raises:
        HTTPException: If access is denied
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = SelfCareNudgesService(db)
    nudges = service.get_current_period_nudges(user_id)
    
    return nudges


@router.get("/history/{user_id}", response_model=List[Dict[str, Any]])
def get_nudges_history(
    user_id: UUID,
    limit: int = 10,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Get historical self-care nudges for a user.
    
    Args:
        user_id: ID of the user
        limit: Maximum number of weeks to return (default: 10)
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        List of nudges with decrypted content
        
    Raises:
        HTTPException: If access is denied
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = SelfCareNudgesService(db)
    history = service.get_user_nudges_history(user_id, limit=limit)
    
    return history


@router.post("/generate/{user_id}", response_model=Dict[str, Any])
def generate_nudges(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Manually generate self-care nudges for the last 7 days.
    
    This endpoint is primarily for testing and manual generation.
    In production, nudges are generated automatically via cron job.
    
    Args:
        user_id: ID of the user
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Generated nudges data or error message
        
    Raises:
        HTTPException: If access is denied or generation fails
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = SelfCareNudgesService(db)
    period_start, period_end = service.get_period_dates()
    
    # Attempt to generate nudges for the last 7 days
    result = service.generate_nudges_for_period(user_id, period_start, period_end)
    
    if result is None:
        # Check why generation failed
        eligibility = service.check_memory_anchor_eligibility(user_id, period_start, period_end)
        
        if not eligibility['eligible']:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "message": "Insufficient memory anchor activity for self-care nudges",
                    "memory_anchor_count": eligibility['memory_anchor_count'],
                    "minimum_required": eligibility['minimum_required']
                }
            )
        
        # Check if nudges already exist
        if service.nudges_exist_for_period(user_id, period_start):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Self-care nudges already exist for this period"
            )
        
        # Generic error
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate self-care nudges"
        )
    
    return {
        "success": True,
        "message": "Self-care nudges generated successfully",
        "nudges": result['nudges'],
        "weekly_theme": result['weekly_theme']
    }


@router.get("/eligibility-check/{user_id}", response_model=Dict[str, Any])
def check_nudges_eligibility(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Check if user has sufficient memory anchor activity for nudges generation.
    
    Args:
        user_id: ID of the user
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Eligibility check results including memory anchor count and nudges existence
        
    Raises:
        HTTPException: If access is denied
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = SelfCareNudgesService(db)
    period_start, period_end = service.get_period_dates()
    eligibility = service.check_memory_anchor_eligibility(user_id, period_start, period_end)
    
    # Add nudges existence check
    nudges_exist = service.nudges_exist_for_period(user_id, period_start)
    
    return {
        **eligibility,
        "nudges_exist": nudges_exist,
        "can_generate": eligibility['eligible'] and not nudges_exist
    }


@router.post("/batch-generate", response_model=Dict[str, Any])
def batch_generate_self_care_nudges(
    db: Session = Depends(get_db)
):
    """
    Batch generate self-care nudges for all eligible users.
    
    This endpoint is designed to be called by cron jobs and doesn't require authentication.
    It processes all users who:
    1. Had sufficient memory anchor activity in the last 7 days (2+ memory anchors)
    2. Don't already have nudges for this period
    
    Returns:
        Statistics about the batch processing run including users processed,
        nudges created, and any errors encountered
    """
    import logging
    import time
    from datetime import timedelta
    from sqlalchemy import select, distinct
    from app.models.models import MemoryAnchor, User
    
    logger = logging.getLogger(__name__)
    logger.info("Starting batch self-care nudges generation")
    
    start_time = time.time()
    service = SelfCareNudgesService(db)
    period_start, period_end = service.get_period_dates()
    
    stats = {
        'users_processed': 0,
        'nudges_generated': 0,
        'users_not_eligible': 0,
        'users_already_have_nudges': 0,
        'processing_time': 0,
        'errors': [],
        'period_processed': f"{period_start} to {period_end}"
    }
    
    try:
        # Get all users with memory anchors in the last 7 days
        user_ids = (
            db.query(distinct(MemoryAnchor.user_id))
            .filter(
                MemoryAnchor.created_at >= period_start,
                MemoryAnchor.created_at < period_end + timedelta(days=1)
            )
            .all()
        )
        
        user_ids = [uid[0] for uid in user_ids]
        logger.info(f"Found {len(user_ids)} users with memory anchors in last 7 days")
        
        # Process each user
        for user_id in user_ids:
            try:
                # Check eligibility
                eligibility = service.check_memory_anchor_eligibility(user_id, period_start, period_end)
                
                if not eligibility['eligible']:
                    stats['users_not_eligible'] += 1
                    continue
                
                # Check if nudges already exist
                if service.nudges_exist_for_period(user_id, period_start):
                    stats['users_already_have_nudges'] += 1
                    continue
                
                # Generate nudges
                result = service.generate_nudges_for_period(user_id, period_start, period_end)
                
                stats['users_processed'] += 1
                
                if result:
                    stats['nudges_generated'] += 1
                    logger.info(f"Generated self-care nudges for user {user_id}")
                    
            except Exception as e:
                error_msg = f"Failed to process user {user_id}: {str(e)}"
                logger.error(error_msg)
                stats['errors'].append(error_msg)
                
        stats['processing_time'] = time.time() - start_time
        
        logger.info(
            f"Batch self-care nudges generation completed: "
            f"{stats['nudges_generated']} nudges generated for "
            f"{stats['users_processed']} users in {stats['processing_time']:.2f} seconds"
        )
        
        return {
            "success": True,
            "message": "Batch self-care nudges generation completed",
            "statistics": stats
        }
        
    except Exception as e:
        logger.error(f"Batch self-care nudges generation failed: {str(e)}")
        stats['processing_time'] = time.time() - start_time
        stats['errors'].append(f"Critical error: {str(e)}")
        
        return {
            "success": False,
            "message": "Batch self-care nudges generation failed",
            "error": str(e),
            "statistics": stats
        }


@router.get("/trigger-external", response_model=Dict[str, Any])
def trigger_nudges_external():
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
        import logging
        
        logger = logging.getLogger(__name__)
        
        def background_batch_generation():
            """Run batch generation in background thread."""
            try:
                domain = os.environ.get('REPLIT_DEPLOYMENT_URL', 'http://localhost:5000')
                logger.info("Starting background self-care nudges batch generation...")
                
                response = requests.post(
                    f"{domain}/api/v1/self-care-nudges/batch-generate",
                    headers={"Content-Type": "application/json"},
                    timeout=600  # 10 minutes for batch processing
                )
                
                if response.status_code == 200:
                    result = response.json()
                    logger.info(f"Background batch generation completed: {result.get('statistics', {}).get('nudges_generated', 0)} nudges generated")
                else:
                    logger.error(f"Background batch generation failed with status {response.status_code}")
                    
            except Exception as e:
                logger.error(f"Background batch generation error: {str(e)}")
        
        # Start background processing
        thread = threading.Thread(target=background_batch_generation, daemon=True)
        thread.start()
        
        # Return immediate response
        return {
            "success": True,
            "message": "Self-care nudges batch generation triggered successfully",
            "status": "processing_in_background",
            "triggered_at": "Sunday 4:00 AM GMT"
        }
        
    except Exception as e:
        return {
            "success": False,
            "message": "Failed to trigger self-care nudges generation",
            "error": str(e)
        }
