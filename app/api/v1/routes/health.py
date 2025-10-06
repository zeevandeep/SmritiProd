"""
Health check routes for API v1.
"""
from fastapi import APIRouter

from app.schemas.schemas import HealthCheck

router = APIRouter()


@router.get("/", response_model=HealthCheck)
def health_check():
    """
    Check API health status.
    
    Returns:
        HealthCheck: API health status information
    """
    return {
        "status": "healthy",
        "version": "1.0.0"
    }


@router.get("/wake-up")
def wake_up():
    """
    Lightweight endpoint to wake up sleeping Replit deployment.
    
    Used by keep-alive cron jobs to prevent cold starts before actual batch processing.
    Responds immediately with minimal processing.
    
    Returns:
        Simple success message
    """
    return {
        "status": "awake",
        "message": "Deployment is ready"
    }