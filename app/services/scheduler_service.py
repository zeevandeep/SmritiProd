"""
Background scheduler service for automated tasks.
Handles weekly insights generation and other recurring tasks.
"""

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Optional

import requests
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)


class SchedulerService:
    """Service for managing background scheduled tasks."""
    
    def __init__(self, base_url: str = "http://localhost:5000"):
        self.scheduler: Optional[BackgroundScheduler] = None
        self.base_url = base_url
        self._lock = threading.Lock()
        
    def start(self):
        """Start the background scheduler."""
        with self._lock:
            if self.scheduler is not None:
                logger.warning("Scheduler is already running")
                return
                
            logger.info("Starting background scheduler service")
            self.scheduler = BackgroundScheduler()
            
            # Add weekly insights job - every Sunday at 12 PM GMT
            self.scheduler.add_job(
                func=self._generate_weekly_insights,
                trigger=CronTrigger(
                    day_of_week=6,  # Sunday (0=Monday, 6=Sunday in APScheduler)
                    hour=12,
                    minute=0,
                    timezone='UTC'  # GMT is UTC
                ),
                id='weekly_insights',
                name='Weekly Insights Generation',
                replace_existing=True
            )
            
            # Add self-care nudges job - every Sunday at 12:05 PM GMT (5 minutes after insights)
            self.scheduler.add_job(
                func=self._generate_self_care_nudges,
                trigger=CronTrigger(
                    day_of_week=6,  # Sunday (0=Monday, 6=Sunday in APScheduler)
                    hour=12,
                    minute=5,
                    timezone='UTC'  # GMT is UTC
                ),
                id='self_care_nudges',
                name='Self-Care Nudges Generation',
                replace_existing=True
            )
            
            self.scheduler.start()
            logger.info("Background scheduler started successfully")
            
    def stop(self):
        """Stop the background scheduler."""
        with self._lock:
            if self.scheduler is not None:
                logger.info("Stopping background scheduler service")
                self.scheduler.shutdown()
                self.scheduler = None
                logger.info("Background scheduler stopped")
    
    def _generate_weekly_insights(self):
        """
        Background job to generate weekly insights for all eligible users.
        Called every Sunday at 12 PM GMT.
        """
        logger.info("Starting scheduled weekly insights generation")
        
        try:
            # Call the batch generation endpoint
            response = requests.post(
                f"{self.base_url}/api/v1/weekly-insights/batch-generate",
                headers={"Content-Type": "application/json"},
                timeout=300  # 5 minute timeout
            )
            
            if response.status_code == 200:
                result = response.json()
                stats = result.get('statistics', {})
                
                logger.info(
                    f"Weekly insights generation completed successfully: "
                    f"{stats.get('insights_generated', 0)} insights generated for "
                    f"{stats.get('users_processed', 0)} users in "
                    f"{stats.get('processing_time', 0):.2f} seconds"
                )
                
                # Log any errors that occurred during processing
                if stats.get('errors'):
                    logger.warning(f"Processing errors occurred: {stats['errors']}")
                    
            else:
                logger.error(
                    f"Weekly insights generation failed with status {response.status_code}: "
                    f"{response.text}"
                )
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to call weekly insights API: {e}")
        except Exception as e:
            logger.error(f"Unexpected error in weekly insights generation: {e}")
    
    def _generate_self_care_nudges(self):
        """
        Background job to generate self-care nudges for all eligible users.
        Called every Sunday at 12:05 PM GMT (5 minutes after insights).
        """
        logger.info("Starting scheduled self-care nudges generation")
        
        try:
            # Call the batch generation endpoint
            response = requests.post(
                f"{self.base_url}/api/v1/self-care-nudges/batch-generate",
                headers={"Content-Type": "application/json"},
                timeout=300  # 5 minute timeout
            )
            
            if response.status_code == 200:
                result = response.json()
                stats = result.get('statistics', {})
                
                logger.info(
                    f"Self-care nudges generation completed successfully: "
                    f"{stats.get('nudges_generated', 0)} nudges generated for "
                    f"{stats.get('users_processed', 0)} users in "
                    f"{stats.get('processing_time', 0):.2f} seconds"
                )
                
                # Log any errors that occurred during processing
                if stats.get('errors'):
                    logger.warning(f"Processing errors occurred: {stats['errors']}")
                    
            else:
                logger.error(
                    f"Self-care nudges generation failed with status {response.status_code}: "
                    f"{response.text}"
                )
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to call self-care nudges API: {e}")
        except Exception as e:
            logger.error(f"Unexpected error in self-care nudges generation: {e}")
    
    def get_job_status(self) -> dict:
        """Get status information about scheduled jobs."""
        if self.scheduler is None:
            return {"scheduler_running": False, "jobs": []}
        
        jobs = []
        for job in self.scheduler.get_jobs():
            next_run = job.next_run_time
            jobs.append({
                "id": job.id,
                "name": job.name,
                "next_run": next_run.isoformat() if next_run else None,
                "trigger": str(job.trigger)
            })
        
        return {
            "scheduler_running": True,
            "jobs": jobs
        }
    
    def trigger_weekly_insights_now(self) -> bool:
        """Manually trigger the weekly insights generation job."""
        try:
            self._generate_weekly_insights()
            return True
        except Exception as e:
            logger.error(f"Failed to manually trigger weekly insights: {e}")
            return False


# Global scheduler instance
_scheduler_service: Optional[SchedulerService] = None


def get_scheduler_service() -> SchedulerService:
    """Get the global scheduler service instance."""
    global _scheduler_service
    if _scheduler_service is None:
        _scheduler_service = SchedulerService()
    return _scheduler_service


def start_scheduler():
    """Start the global scheduler service."""
    scheduler = get_scheduler_service()
    scheduler.start()


def stop_scheduler():
    """Stop the global scheduler service."""
    scheduler = get_scheduler_service()
    scheduler.stop()