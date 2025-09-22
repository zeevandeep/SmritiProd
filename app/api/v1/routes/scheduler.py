"""
Scheduler management routes for API v1.
"""
from typing import Dict, Any

from fastapi import APIRouter, HTTPException, status

from app.services.scheduler_service import get_scheduler_service

router = APIRouter()


@router.get("/status", response_model=Dict[str, Any])
def get_scheduler_status():
    """
    Get the current status of the background scheduler.
    
    Returns:
        Status information including whether scheduler is running and job details
    """
    scheduler = get_scheduler_service()
    return scheduler.get_job_status()


@router.post("/trigger-weekly-insights", response_model=Dict[str, Any])
def trigger_weekly_insights():
    """
    Manually trigger the weekly insights generation job.
    
    This endpoint is for testing purposes and will run the job immediately
    instead of waiting for the scheduled time.
    
    Returns:
        Success status and message
    """
    scheduler = get_scheduler_service()
    
    if scheduler.trigger_weekly_insights_now():
        return {
            "success": True,
            "message": "Weekly insights generation triggered successfully"
        }
    else:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to trigger weekly insights generation"
        )