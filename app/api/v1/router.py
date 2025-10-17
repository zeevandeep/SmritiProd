"""
API v1 router for the Smriti application.

This module defines the main router for the v1 API and includes all route modules.
"""
from fastapi import APIRouter

from app.api.v1.routes import users, sessions, health, nodes, edges, reflections, audio, auth, google_oauth, weekly_insights, scheduler, emotional_timeline, self_care_nudges, user_entities, notifications, realtime
from app.api.v1 import ask_smriti, journal

# Create main v1 router with custom JSON response for proper timezone handling
router = APIRouter()

# Include route modules
router.include_router(auth.router, prefix="/auth", tags=["authentication"])
router.include_router(google_oauth.router)
router.include_router(users.router, prefix="/users", tags=["users"])
router.include_router(sessions.router, prefix="/sessions", tags=["sessions"])
router.include_router(nodes.router, prefix="/nodes", tags=["nodes"])
router.include_router(edges.router, prefix="/edges", tags=["edges"])
router.include_router(reflections.router, prefix="/reflections", tags=["reflections"])
router.include_router(audio.router, prefix="/audio", tags=["audio"])
router.include_router(ask_smriti.router, prefix="/reflect", tags=["reflect"])
router.include_router(journal.router, prefix="/journal", tags=["journal"])
router.include_router(health.router, prefix="/health", tags=["health"])
router.include_router(weekly_insights.router, prefix="/weekly-insights", tags=["weekly_insights"])
router.include_router(self_care_nudges.router, prefix="/self-care-nudges", tags=["self_care_nudges"])
router.include_router(emotional_timeline.router, prefix="/emotional-timeline", tags=["emotional_timeline"])
router.include_router(user_entities.router, prefix="/user-entities", tags=["user_entities"])
router.include_router(scheduler.router, prefix="/scheduler", tags=["scheduler"])
router.include_router(notifications.router, prefix="/notifications", tags=["notifications"])
router.include_router(realtime.router, prefix="/realtime", tags=["realtime"])