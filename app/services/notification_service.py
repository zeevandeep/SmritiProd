"""
Firebase Cloud Messaging Notification Service

Handles push notification delivery for:
- Weekly insights generation
- Self-care nudges creation
- Entity review reminders
- Journal reminders
"""
import logging
import os
import json
from typing import List, Optional, Dict, Any
from uuid import UUID

from sqlalchemy.orm import Session
from firebase_admin import credentials, initialize_app, messaging
import firebase_admin

from app.models.models import UserFCMToken

logger = logging.getLogger(__name__)


class NotificationService:
    """Service for managing Firebase Cloud Messaging push notifications."""
    
    _initialized = False
    
    def __init__(self, db: Session):
        self.db = db
        self._initialize_firebase()
    
    def _initialize_firebase(self):
        """Initialize Firebase Admin SDK (only once)."""
        if NotificationService._initialized:
            return
        
        try:
            # Try to get service account from environment variable (JSON string)
            service_account_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT")
            
            if service_account_json:
                # Parse JSON from environment variable
                service_account_dict = json.loads(service_account_json)
                cred = credentials.Certificate(service_account_dict)
                initialize_app(cred)
                NotificationService._initialized = True
                logger.info("Firebase Admin SDK initialized successfully from environment variable")
            elif os.path.exists("firebase-service-account.json"):
                # Fallback to file-based credential
                cred = credentials.Certificate("firebase-service-account.json")
                initialize_app(cred)
                NotificationService._initialized = True
                logger.info("Firebase Admin SDK initialized successfully from file")
            else:
                logger.warning("Firebase service account not configured. Push notifications will be disabled.")
                logger.warning("Set FIREBASE_SERVICE_ACCOUNT env var or place firebase-service-account.json in root")
        except Exception as e:
            logger.error(f"Failed to initialize Firebase Admin SDK: {e}")
    
    def get_user_tokens(self, user_id: UUID) -> List[str]:
        """
        Get all active FCM tokens for a user.
        
        Args:
            user_id: User's UUID
            
        Returns:
            List of active FCM token strings
        """
        try:
            tokens = self.db.query(UserFCMToken).filter(
                UserFCMToken.user_id == user_id,
                UserFCMToken.is_active == True
            ).all()
            
            return [token.fcm_token for token in tokens]
        except Exception as e:
            logger.error(f"Failed to get FCM tokens for user {user_id}: {e}")
            return []
    
    def register_token(
        self, 
        user_id: UUID, 
        fcm_token: str, 
        device_type: str = "web",
        device_id: Optional[str] = None
    ) -> bool:
        """
        Register or update an FCM token for a user.
        
        Args:
            user_id: User's UUID
            fcm_token: FCM registration token
            device_type: Type of device ('android', 'ios', 'web')
            device_id: Optional unique device identifier
            
        Returns:
            True if successful, False otherwise
        """
        try:
            # Check if token already exists
            existing_token = self.db.query(UserFCMToken).filter(
                UserFCMToken.fcm_token == fcm_token
            ).first()
            
            if existing_token:
                # Update existing token
                existing_token.user_id = user_id
                existing_token.device_type = device_type
                existing_token.device_id = device_id
                existing_token.is_active = True
                logger.info(f"Updated existing FCM token for user {user_id}")
            else:
                # Create new token
                new_token = UserFCMToken(
                    user_id=user_id,
                    fcm_token=fcm_token,
                    device_type=device_type,
                    device_id=device_id,
                    is_active=True
                )
                self.db.add(new_token)
                logger.info(f"Registered new FCM token for user {user_id}")
            
            self.db.commit()
            return True
        except Exception as e:
            logger.error(f"Failed to register FCM token for user {user_id}: {e}")
            self.db.rollback()
            return False
    
    def deactivate_token(self, fcm_token: str) -> bool:
        """
        Deactivate an FCM token (soft delete).
        
        Args:
            fcm_token: The FCM token to deactivate
            
        Returns:
            True if successful, False otherwise
        """
        try:
            token = self.db.query(UserFCMToken).filter(
                UserFCMToken.fcm_token == fcm_token
            ).first()
            
            if token:
                token.is_active = False
                self.db.commit()
                logger.info(f"Deactivated FCM token")
                return True
            return False
        except Exception as e:
            logger.error(f"Failed to deactivate FCM token: {e}")
            self.db.rollback()
            return False
    
    def send_weekly_insight_notification(self, user_id: UUID, insight_id: UUID) -> Dict[str, Any]:
        """
        Send push notification for new weekly insight.
        
        Args:
            user_id: User's UUID
            insight_id: Weekly insight UUID
            
        Returns:
            Dict with success status and details
        """
        if not NotificationService._initialized:
            return {"success": False, "error": "Firebase not initialized"}
        
        tokens = self.get_user_tokens(user_id)
        
        if not tokens:
            logger.info(f"No FCM tokens found for user {user_id}")
            return {"success": False, "error": "No tokens registered"}
        
        try:
            # Build notification message
            message = messaging.MulticastMessage(
                notification=messaging.Notification(
                    title="🌟 Your Weekly Insight is Ready",
                    body="Discover patterns and reflections from your week"
                ),
                data={
                    "type": "weekly_insight",
                    "insight_id": str(insight_id),
                    "click_action": f"/insights/{insight_id}"
                },
                tokens=tokens,
                android=messaging.AndroidConfig(
                    priority="high",
                    notification=messaging.AndroidNotification(
                        icon="notification_icon",
                        color="#6366f1"
                    )
                ),
                webpush=messaging.WebpushConfig(
                    notification=messaging.WebpushNotification(
                        icon="/static/icon-192.png"
                    )
                )
            )
            
            # Send the message (use send_each_for_multicast for firebase_admin)
            batch_response = messaging.send_each_for_multicast(message)
            
            logger.info(f"Weekly insight notification sent to {batch_response.success_count}/{len(tokens)} devices")
            
            # Handle failed tokens
            if batch_response.failure_count > 0:
                failed_tokens = [tokens[idx] for idx, resp in enumerate(batch_response.responses) if not resp.success]
                logger.warning(f"Failed to send to {len(failed_tokens)} tokens")
                
                # Deactivate invalid tokens
                for token in failed_tokens:
                    self.deactivate_token(token)
            
            return {
                "success": True,
                "sent_count": batch_response.success_count,
                "failed_count": batch_response.failure_count
            }
        except Exception as e:
            logger.error(f"Failed to send weekly insight notification: {e}")
            return {"success": False, "error": str(e)}
    
    def send_self_care_nudge_notification(self, user_id: UUID, nudge_id: UUID) -> Dict[str, Any]:
        """
        Send push notification for new self-care nudges.
        
        Args:
            user_id: User's UUID
            nudge_id: Self-care nudge UUID
            
        Returns:
            Dict with success status and details
        """
        if not NotificationService._initialized:
            return {"success": False, "error": "Firebase not initialized"}
        
        tokens = self.get_user_tokens(user_id)
        
        if not tokens:
            logger.info(f"No FCM tokens found for user {user_id}")
            return {"success": False, "error": "No tokens registered"}
        
        try:
            # Build notification message
            message = messaging.MulticastMessage(
                notification=messaging.Notification(
                    title="💙 New Self-Care Suggestions",
                    body="Personalized nudges based on your journey this week"
                ),
                data={
                    "type": "self_care_nudge",
                    "nudge_id": str(nudge_id),
                    "click_action": f"/self-care/{nudge_id}"
                },
                tokens=tokens,
                android=messaging.AndroidConfig(
                    priority="high",
                    notification=messaging.AndroidNotification(
                        icon="notification_icon",
                        color="#6366f1"
                    )
                ),
                webpush=messaging.WebpushConfig(
                    notification=messaging.WebpushNotification(
                        icon="/static/icon-192.png"
                    )
                )
            )
            
            # Send the message (use send_each_for_multicast for firebase_admin)
            batch_response = messaging.send_each_for_multicast(message)
            
            logger.info(f"Self-care nudge notification sent to {batch_response.success_count}/{len(tokens)} devices")
            
            # Handle failed tokens
            if batch_response.failure_count > 0:
                failed_tokens = [tokens[idx] for idx, resp in enumerate(batch_response.responses) if not resp.success]
                logger.warning(f"Failed to send to {len(failed_tokens)} tokens")
                
                # Deactivate invalid tokens
                for token in failed_tokens:
                    self.deactivate_token(token)
            
            return {
                "success": True,
                "sent_count": batch_response.success_count,
                "failed_count": batch_response.failure_count
            }
        except Exception as e:
            logger.error(f"Failed to send self-care nudge notification: {e}")
            return {"success": False, "error": str(e)}
    
    def send_entity_review_notification(self, user_id: UUID, entity_count: int) -> Dict[str, Any]:
        """
        Send push notification for new pending entity reviews.
        
        Args:
            user_id: User's UUID
            entity_count: Number of new entities to review
            
        Returns:
            Dict with success status and details
        """
        if not NotificationService._initialized:
            return {"success": False, "error": "Firebase not initialized"}
        
        tokens = self.get_user_tokens(user_id)
        
        if not tokens:
            logger.info(f"No FCM tokens found for user {user_id}")
            return {"success": False, "error": "No tokens registered"}
        
        try:
            # Build notification body based on count
            if entity_count == 1:
                body = "Help Smriti understand who matters to you"
            else:
                body = f"{entity_count} new mentions need your guidance"
            
            # Build notification message
            message = messaging.MulticastMessage(
                notification=messaging.Notification(
                    title="🔍 New mention found!",
                    body=body
                ),
                data={
                    "type": "entity_review",
                    "entity_count": str(entity_count),
                    "click_action": "/review-entities"
                },
                tokens=tokens,
                android=messaging.AndroidConfig(
                    priority="high",
                    notification=messaging.AndroidNotification(
                        icon="notification_icon",
                        color="#6366f1"
                    )
                ),
                webpush=messaging.WebpushConfig(
                    notification=messaging.WebpushNotification(
                        icon="/static/icon-192.png"
                    )
                )
            )
            
            # Send the message (use send_each_for_multicast for firebase_admin)
            batch_response = messaging.send_each_for_multicast(message)
            
            logger.info(f"Entity review notification sent to {batch_response.success_count}/{len(tokens)} devices")
            
            # Handle failed tokens
            if batch_response.failure_count > 0:
                failed_tokens = [tokens[idx] for idx, resp in enumerate(batch_response.responses) if not resp.success]
                logger.warning(f"Failed to send to {len(failed_tokens)} tokens")
                
                # Deactivate invalid tokens
                for token in failed_tokens:
                    self.deactivate_token(token)
            
            return {
                "success": True,
                "sent_count": batch_response.success_count,
                "failed_count": batch_response.failure_count
            }
        except Exception as e:
            logger.error(f"Failed to send entity review notification: {e}")
            return {"success": False, "error": str(e)}
    
    def send_journal_reminder_notification(self, user_id: UUID) -> Dict[str, Any]:
        """
        Send push notification to remind user to journal.
        
        Args:
            user_id: User's UUID
            
        Returns:
            Dict with success status and details
        """
        if not NotificationService._initialized:
            return {"success": False, "error": "Firebase not initialized"}
        
        tokens = self.get_user_tokens(user_id)
        
        if not tokens:
            logger.info(f"No FCM tokens found for user {user_id}")
            return {"success": False, "error": "No tokens registered"}
        
        try:
            # Build notification message
            message = messaging.MulticastMessage(
                notification=messaging.Notification(
                    title="✨ Share your thoughts with Smriti",
                    body="Take a moment to reflect on your day"
                ),
                data={
                    "type": "journal_reminder",
                    "click_action": "/reflect"
                },
                tokens=tokens,
                android=messaging.AndroidConfig(
                    priority="high",
                    notification=messaging.AndroidNotification(
                        icon="notification_icon",
                        color="#6366f1"
                    )
                ),
                webpush=messaging.WebpushConfig(
                    notification=messaging.WebpushNotification(
                        icon="/static/icon-192.png"
                    )
                )
            )
            
            # Send the message (use send_each_for_multicast for firebase_admin)
            batch_response = messaging.send_each_for_multicast(message)
            
            logger.info(f"Journal reminder notification sent to {batch_response.success_count}/{len(tokens)} devices")
            
            # Handle failed tokens
            if batch_response.failure_count > 0:
                failed_tokens = [tokens[idx] for idx, resp in enumerate(batch_response.responses) if not resp.success]
                logger.warning(f"Failed to send to {len(failed_tokens)} tokens")
                
                # Deactivate invalid tokens
                for token in failed_tokens:
                    self.deactivate_token(token)
            
            return {
                "success": True,
                "sent_count": batch_response.success_count,
                "failed_count": batch_response.failure_count
            }
        except Exception as e:
            logger.error(f"Failed to send journal reminder notification: {e}")
            return {"success": False, "error": str(e)}
