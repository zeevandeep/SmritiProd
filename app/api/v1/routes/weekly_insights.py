"""
Weekly insights management routes for API v1.
"""
from typing import List, Dict, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.services.weekly_insights_service import WeeklyInsightsService
from app.utils.api_auth import get_current_user_from_jwt, verify_user_access

router = APIRouter()


@router.get("/user/{user_id}", response_model=List[Dict[str, Any]])
def get_user_weekly_insights(
    user_id: UUID,
    limit: int = 10,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Get weekly insights for a user.
    
    Args:
        user_id: ID of the user
        limit: Maximum number of insights to return (default: 10)
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        List of weekly insights with decrypted content
        
    Raises:
        HTTPException: If access is denied
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = WeeklyInsightsService(db)
    insights = service.get_user_insights(user_id, limit=limit)
    
    return insights


@router.post("/generate/{user_id}", response_model=Dict[str, Any])
def generate_weekly_insight(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Manually generate a weekly insight for the current week.
    
    This endpoint is primarily for testing and manual generation.
    In production, insights are generated automatically via cron job.
    
    Args:
        user_id: ID of the user
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Generated insight data or error message
        
    Raises:
        HTTPException: If access is denied or generation fails
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = WeeklyInsightsService(db)
    
    # Attempt to create insight for current week
    insight = service.create_insight(user_id)
    
    if insight is None:
        # Check why creation failed (memory anchor-based eligibility)
        activity_check = service.check_memory_anchor_activity(user_id, service.get_week_start_date())
        
        if not activity_check['eligible']:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "message": "Insufficient memory anchor activity for weekly insight",
                    "memory_anchor_count": activity_check['memory_anchor_count'],
                    "minimum_required": activity_check['minimum_required']
                }
            )
        
        # Check if insight already exists
        if service.insight_exists_for_week(user_id, service.get_week_start_date()):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Weekly insight already exists for current week"
            )
        
        # Generic error
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate weekly insight"
        )
    
    return {
        "success": True,
        "message": "Weekly insight generated successfully",
        "insight": insight
    }


@router.get("/activity-check/{user_id}", response_model=Dict[str, Any])
def check_weekly_activity(
    user_id: UUID,
    db: Session = Depends(get_db),
    current_user_id: str = Depends(get_current_user_from_jwt)
):
    """
    Check if user has sufficient memory anchor activity for weekly insight generation.
    
    Args:
        user_id: ID of the user
        db: Database session
        current_user_id: Authenticated user ID from JWT
        
    Returns:
        Activity check results including eligibility and memory anchor count
        
    Raises:
        HTTPException: If access is denied
    """
    # Verify user has access to this data
    verify_user_access(str(user_id), current_user_id)
    
    service = WeeklyInsightsService(db)
    week_start = service.get_week_start_date()
    activity_check = service.check_memory_anchor_activity(user_id, week_start)
    
    # Add insight existence check
    insight_exists = service.insight_exists_for_week(user_id, week_start)
    
    return {
        **activity_check,
        "insight_exists": insight_exists,
        "can_generate": activity_check['eligible'] and not insight_exists
    }


@router.post("/batch-generate", response_model=Dict[str, Any])
def batch_generate_weekly_insights(
    db: Session = Depends(get_db)
):
    """
    Batch generate weekly insights for all eligible users.
    
    This endpoint is designed to be called by cron jobs and doesn't require authentication.
    It processes all users who:
    1. Had sufficient conversation activity last week (2+ unique conversations)
    2. Don't already have an insight for that week
    
    Returns:
        Statistics about the batch processing run including users processed,
        insights created, and any errors encountered
    """
    import logging
    import time
    from datetime import datetime, timedelta
    
    logger = logging.getLogger(__name__)
    
    logger.info("=" * 80)
    logger.info(f"[BATCH-GENERATE] Weekly insights batch endpoint called at {datetime.utcnow().isoformat()}")
    logger.info("=" * 80)
    
    start_time = time.time()
    service = WeeklyInsightsService(db)
    
    stats = {
        'users_processed': 0,
        'insights_generated': 0,
        'users_not_eligible': 0,
        'users_already_have_insights': 0,
        'processing_time': 0,
        'errors': [],
        'week_processed': str(service.get_week_start_date() - timedelta(days=7))  # Last week
    }
    
    logger.info(f"[BATCH-GENERATE] Target week: {stats['week_processed']}")
    
    try:
        # Get users needing insights (for last week)
        logger.info("[BATCH-GENERATE] Querying database for users needing insights...")
        users_needing_insights = service.get_users_needing_insights()
        logger.info(f"[BATCH-GENERATE] Found {len(users_needing_insights)} users needing weekly insights")
        logger.info(f"[BATCH-GENERATE] User IDs: {[str(uid) for uid in users_needing_insights]}")
        
        # Process each user
        for idx, user_id in enumerate(users_needing_insights, 1):
            logger.info(f"[BATCH-GENERATE] Processing user {idx}/{len(users_needing_insights)}: {user_id}")
            try:
                # Generate insight for last week
                last_week_start = service.get_week_start_date() - timedelta(days=7)
                logger.info(f"[BATCH-GENERATE] Calling create_insight for user {user_id}, week {last_week_start}")
                
                insight = service.create_insight(user_id, week_start=last_week_start)
                
                stats['users_processed'] += 1
                
                if insight:
                    stats['insights_generated'] += 1
                    logger.info(f"[BATCH-GENERATE] ✅ Generated weekly insight for user {user_id}")
                else:
                    stats['users_already_have_insights'] += 1
                    logger.info(f"[BATCH-GENERATE] ⏭️ User {user_id} already has insight for week {last_week_start}")
                    
            except Exception as e:
                error_msg = f"Failed to process user {user_id}: {str(e)}"
                logger.error(f"[BATCH-GENERATE] ❌ {error_msg}")
                import traceback
                logger.error(f"[BATCH-GENERATE] Traceback:\n{traceback.format_exc()}")
                stats['errors'].append(error_msg)
                
        stats['processing_time'] = time.time() - start_time
        
        logger.info("=" * 80)
        logger.info(
            f"[BATCH-GENERATE] ✅ COMPLETED: "
            f"{stats['insights_generated']} insights generated for "
            f"{stats['users_processed']} users in {stats['processing_time']:.2f} seconds"
        )
        logger.info(f"[BATCH-GENERATE] Already had insights: {stats['users_already_have_insights']}")
        logger.info(f"[BATCH-GENERATE] Errors: {len(stats['errors'])}")
        logger.info("=" * 80)
        
        return {
            "success": True,
            "message": "Batch weekly insights generation completed",
            "statistics": stats
        }
        
    except Exception as e:
        logger.error(f"Batch weekly insights generation failed: {str(e)}")
        stats['processing_time'] = time.time() - start_time
        stats['errors'].append(f"Critical error: {str(e)}")
        
        return {
            "success": False,
            "message": "Batch weekly insights generation failed",
            "error": str(e),
            "statistics": stats
        }


@router.get("/trigger-external", response_model=Dict[str, Any])
def trigger_weekly_insights_external():
    """
    Ultra-fast trigger endpoint for external cron services.
    
    This endpoint responds immediately and triggers batch processing in the background.
    Perfect for external cron services with short timeout limits.
    
    Returns:
        Immediate success response while processing happens in background
    """
    import threading
    import requests
    import os
    import logging
    from datetime import datetime
    
    logger = logging.getLogger(__name__)
    
    logger.info("=" * 80)
    logger.info(f"[WEEKLY INSIGHTS] External trigger endpoint called at {datetime.utcnow().isoformat()}")
    logger.info("=" * 80)
    
    try:
        def background_batch_generation():
            """Run batch generation in background thread."""
            thread_id = threading.current_thread().ident
            logger.info(f"[WEEKLY INSIGHTS] Background thread {thread_id} started")
            
            try:
                domain = 'http://localhost:5000'
                url = f"{domain}/api/v1/weekly-insights/batch-generate"
                
                logger.info(f"[WEEKLY INSIGHTS] Preparing POST request to {url}")
                logger.info(f"[WEEKLY INSIGHTS] Thread {thread_id} about to make HTTP call")
                
                response = requests.post(
                    url,
                    headers={"Content-Type": "application/json"},
                    timeout=600  # 10 minutes for batch processing
                )
                
                logger.info(f"[WEEKLY INSIGHTS] Thread {thread_id} received HTTP response: {response.status_code}")
                
                if response.status_code == 200:
                    result = response.json()
                    insights_generated = result.get('statistics', {}).get('insights_generated', 0)
                    users_processed = result.get('statistics', {}).get('users_processed', 0)
                    logger.info(f"[WEEKLY INSIGHTS] ✅ SUCCESS: Generated {insights_generated} insights for {users_processed} users")
                    logger.info(f"[WEEKLY INSIGHTS] Full response: {result}")
                else:
                    response_text = response.text[:500]  # First 500 chars
                    logger.error(f"[WEEKLY INSIGHTS] ❌ FAILED: Status {response.status_code}")
                    logger.error(f"[WEEKLY INSIGHTS] Response body: {response_text}")
                    
            except requests.exceptions.Timeout as e:
                logger.error(f"[WEEKLY INSIGHTS] ⏱️ TIMEOUT: Request took longer than 600 seconds: {str(e)}")
            except requests.exceptions.ConnectionError as e:
                logger.error(f"[WEEKLY INSIGHTS] 🔌 CONNECTION ERROR: Could not connect to {url}: {str(e)}")
            except Exception as e:
                logger.error(f"[WEEKLY INSIGHTS] ⚠️ UNEXPECTED ERROR in background thread: {type(e).__name__}: {str(e)}")
                import traceback
                logger.error(f"[WEEKLY INSIGHTS] Traceback:\n{traceback.format_exc()}")
            finally:
                logger.info(f"[WEEKLY INSIGHTS] Background thread {thread_id} finished")
        
        # Start background processing
        logger.info("[WEEKLY INSIGHTS] Creating background thread...")
        thread = threading.Thread(target=background_batch_generation, daemon=True)
        thread.start()
        logger.info(f"[WEEKLY INSIGHTS] Background thread started with ID: {thread.ident}")
        
        # Return immediate response
        response_data = {
            "success": True,
            "message": "Weekly insights batch generation triggered successfully",
            "status": "processing_in_background",
            "triggered_at": f"{datetime.utcnow().isoformat()}Z",
            "thread_id": thread.ident
        }
        logger.info(f"[WEEKLY INSIGHTS] Returning immediate response: {response_data}")
        return response_data
        
    except Exception as e:
        logger.error(f"[WEEKLY INSIGHTS] ❌ CRITICAL ERROR in trigger endpoint: {type(e).__name__}: {str(e)}")
        import traceback
        logger.error(f"[WEEKLY INSIGHTS] Traceback:\n{traceback.format_exc()}")
        return {
            "success": False,
            "message": "Failed to trigger weekly insights generation",
            "error": str(e),
            "error_type": type(e).__name__
        }