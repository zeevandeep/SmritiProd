"""
User Entity Service

Handles business logic for managing user entities:
- Fetching pending entities for review
- Confirming entities with user-selected categories
- Dismissing (deleting) unwanted entities
- Retrieving confirmed entities for AI context injection
"""
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session
from sqlalchemy import and_, func

from app.models.models import UserEntity

logger = logging.getLogger(__name__)


class UserEntityService:
    """Service for managing user entity operations."""
    
    def __init__(self, db: Session):
        self.db = db
    
    def get_pending_count(self, user_id: UUID) -> int:
        """
        Get count of pending entities for a user.
        
        Args:
            user_id: User ID
            
        Returns:
            Count of pending entities
        """
        count = (
            self.db.query(func.count(UserEntity.id))
            .filter(
                and_(
                    UserEntity.user_id == user_id,
                    UserEntity.status == 'pending_review'
                )
            )
            .scalar() or 0
        )
        
        return count
    
    def get_pending_entities(self, user_id: UUID) -> List[Dict[str, Any]]:
        """
        Get all pending entities for review.
        
        Args:
            user_id: User ID
            
        Returns:
            List of entity dicts with id, name, first_seen_date
        """
        entities = (
            self.db.query(UserEntity)
            .filter(
                and_(
                    UserEntity.user_id == user_id,
                    UserEntity.status == 'pending_review'
                )
            )
            .order_by(UserEntity.created_at.desc())  # Newest first
            .all()
        )
        
        return [
            {
                'id': str(entity.id),
                'name': entity.entity_name,
                'first_seen_date': entity.first_seen_date.isoformat(),
                'created_at': entity.created_at.isoformat()
            }
            for entity in entities
        ]
    
    def confirm_entity(
        self,
        entity_id: UUID,
        user_id: UUID,
        entity_type: str,
        entity_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Confirm an entity and set its type, optionally updating the entity name.
        
        Args:
            entity_id: Entity ID
            user_id: User ID (for verification)
            entity_type: Category selected by user
            entity_name: Optional corrected entity name (to fix spelling errors)
            
        Returns:
            Result dict with status and entity info
        """
        # Fetch entity
        entity = (
            self.db.query(UserEntity)
            .filter(
                and_(
                    UserEntity.id == entity_id,
                    UserEntity.user_id == user_id,
                    UserEntity.status == 'pending_review'
                )
            )
            .first()
        )
        
        if not entity:
            logger.warning(f"Entity {entity_id} not found or already confirmed for user {user_id}")
            return {
                'success': False,
                'error': 'Entity not found or already confirmed'
            }
        
        # Update entity
        try:
            entity.entity_type = entity_type
            entity.status = 'confirmed'
            entity.updated_at = datetime.now()
            
            # Update entity name if provided (for spelling corrections)
            if entity_name and entity_name.strip():
                old_name = entity.entity_name
                entity.entity_name = entity_name.strip()
                logger.info(f"Updated entity name from '{old_name}' to '{entity.entity_name}'")
            
            self.db.commit()
            
            logger.info(f"Confirmed entity {entity_id} as '{entity_type}' for user {user_id}")
            
            return {
                'success': True,
                'entity': {
                    'id': str(entity.id),
                    'name': entity.entity_name,
                    'type': entity.entity_type,
                    'status': entity.status
                }
            }
            
        except Exception as e:
            logger.error(f"Failed to confirm entity {entity_id}: {e}")
            self.db.rollback()
            return {
                'success': False,
                'error': str(e)
            }
    
    def dismiss_entity(self, entity_id: UUID, user_id: UUID) -> Dict[str, Any]:
        """
        Dismiss (delete) an entity.
        
        Args:
            entity_id: Entity ID
            user_id: User ID (for verification)
            
        Returns:
            Result dict with status
        """
        # Fetch entity
        entity = (
            self.db.query(UserEntity)
            .filter(
                and_(
                    UserEntity.id == entity_id,
                    UserEntity.user_id == user_id
                )
            )
            .first()
        )
        
        if not entity:
            logger.warning(f"Entity {entity_id} not found for user {user_id}")
            return {
                'success': False,
                'error': 'Entity not found'
            }
        
        # Delete entity
        try:
            entity_name = entity.entity_name
            self.db.delete(entity)
            self.db.commit()
            
            logger.info(f"Dismissed entity '{entity_name}' ({entity_id}) for user {user_id}")
            
            return {
                'success': True,
                'message': f"Entity '{entity_name}' dismissed"
            }
            
        except Exception as e:
            logger.error(f"Failed to dismiss entity {entity_id}: {e}")
            self.db.rollback()
            return {
                'success': False,
                'error': str(e)
            }
    
    def get_confirmed_entities(self, user_id: UUID) -> List[Dict[str, str]]:
        """
        Get all confirmed entities for AI context injection.
        
        Args:
            user_id: User ID
            
        Returns:
            List of confirmed entities with name and type
        """
        entities = (
            self.db.query(UserEntity)
            .filter(
                and_(
                    UserEntity.user_id == user_id,
                    UserEntity.status == 'confirmed'
                )
            )
            .order_by(UserEntity.updated_at.desc())  # Most recently confirmed first
            .all()
        )
        
        return [
            {
                'name': entity.entity_name,
                'type': entity.entity_type
            }
            for entity in entities
        ]
    
    def format_context_for_ai(self, user_id: UUID, max_entities: int = 30) -> str:
        """
        Format confirmed entities as context string for AI prompts.
        
        Args:
            user_id: User ID
            max_entities: Maximum number of entities to include (default 30)
            
        Returns:
            Formatted context string
        """
        entities = self.get_confirmed_entities(user_id)
        
        if not entities:
            return ""
        
        # Limit to most recent entities
        entities = entities[:max_entities]
        
        # Group by type
        grouped = {}
        for entity in entities:
            entity_type = entity['type'] or 'other'
            if entity_type not in grouped:
                grouped[entity_type] = []
            grouped[entity_type].append(entity['name'])
        
        # Format as context
        context_lines = ["User context:"]
        for entity_type, names in sorted(grouped.items()):
            # Capitalize type for readability
            type_display = entity_type.replace('_', ' ').title()
            names_str = ', '.join(names)
            context_lines.append(f"- {type_display}: {names_str}")
        
        return '\n'.join(context_lines)
