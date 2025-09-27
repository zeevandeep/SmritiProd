"""
Memory Anchor Repository

Database operations for memory anchors including creation and retrieval.
"""

from typing import List, Optional
from uuid import UUID
from sqlalchemy.orm import Session

from app.models.models import MemoryAnchor
from app.schemas.schemas import MemoryAnchorCreate


def create_memory_anchor(db: Session, anchor_data: MemoryAnchorCreate) -> MemoryAnchor:
    """
    Create a new memory anchor in the database
    
    Args:
        db: Database session
        anchor_data: Memory anchor creation data
        
    Returns:
        Created MemoryAnchor object
    """
    db_anchor = MemoryAnchor(
        user_id=anchor_data.user_id,
        conversation_id=anchor_data.conversation_id,
        tags=anchor_data.tags,
        topics=anchor_data.topics,
        summary_text=anchor_data.summary_text,
        insight=anchor_data.insight,
        embedding=anchor_data.embedding,
        is_encrypted=False  # Initially storing unencrypted for testing
    )
    
    db.add(db_anchor)
    db.flush()  # Get the ID without committing
    db.refresh(db_anchor)
    
    return db_anchor


def get_memory_anchors_by_user(db: Session, user_id: UUID) -> List[MemoryAnchor]:
    """
    Get all memory anchors for a specific user
    
    Args:
        db: Database session
        user_id: User's UUID
        
    Returns:
        List of MemoryAnchor objects
    """
    return db.query(MemoryAnchor).filter(MemoryAnchor.user_id == user_id).all()


def get_memory_anchor_by_id(db: Session, anchor_id: UUID) -> Optional[MemoryAnchor]:
    """
    Get a specific memory anchor by ID
    
    Args:
        db: Database session
        anchor_id: Memory anchor UUID
        
    Returns:
        MemoryAnchor object or None if not found
    """
    return db.query(MemoryAnchor).filter(MemoryAnchor.id == anchor_id).first()


def get_memory_anchors_by_tags(db: Session, user_id: UUID, tags: List[str]) -> List[MemoryAnchor]:
    """
    Get memory anchors for a specific user that match any of the given tags
    
    Args:
        db: Database session
        user_id: User's UUID
        tags: List of tag names to search for
        
    Returns:
        List of MemoryAnchor objects
    """
    from sqlalchemy import func
    return db.query(MemoryAnchor).filter(
        MemoryAnchor.user_id == user_id,
        func.array_position(MemoryAnchor.tags, func.any(tags)) > 0
    ).all()


def get_memory_anchor_by_conversation(db: Session, user_id: UUID, conversation_id: UUID) -> Optional[MemoryAnchor]:
    """
    Get memory anchor for a specific conversation
    
    Args:
        db: Database session
        user_id: User's UUID
        conversation_id: Conversation UUID
        
    Returns:
        MemoryAnchor object or None if not found
    """
    return db.query(MemoryAnchor).filter(
        MemoryAnchor.user_id == user_id,
        MemoryAnchor.conversation_id == conversation_id
    ).first()


