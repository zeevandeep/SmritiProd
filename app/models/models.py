"""
SQLAlchemy database models for the Smriti application.

These models represent the structure of the database tables and their relationships.
They follow the schema defined in the project specifications.
"""
import uuid
from datetime import datetime
from sqlalchemy import (
    Column, ForeignKey, Integer, String, Text, 
    Boolean, Float, Date, DateTime, ARRAY, CheckConstraint, Index
)
from sqlalchemy.dialects.postgresql import UUID, BYTEA  # Using BYTEA for embeddings
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from app.db.database import Base


class User(Base):
    """Base user model."""
    __tablename__ = "users"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, unique=True, nullable=False)
    password_hash = Column(String(256), nullable=True)  # Adding password hash
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    profile = relationship("UserProfile", uselist=False, back_populates="user")
    sessions = relationship("Session", back_populates="user")
    nodes = relationship("Node", back_populates="user")
    edges = relationship("Edge", back_populates="user")
    reflections = relationship("Reflection", back_populates="user")
    feedback = relationship("Feedback", back_populates="user")
    memory_anchors = relationship("MemoryAnchor", back_populates="user")
    weekly_insights = relationship("WeeklyInsight", back_populates="user")
    self_care_nudges = relationship("SelfCareNudge", back_populates="user")
    user_entities = relationship("UserEntity", back_populates="user")
    fcm_tokens = relationship("UserFCMToken", back_populates="user")


class UserProfile(Base):
    """User profile information."""
    __tablename__ = "user_profiles"
    
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True)
    display_name = Column(Text)
    profile_image_url = Column(Text)  # Google OAuth profile picture URL
    birthdate = Column(Date)
    gender = Column(Text)
    language = Column(Text, default='en')
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    tour_completed = Column(Boolean, default=False)

    # Relationships
    user = relationship("User", back_populates="profile")


class UserFCMToken(Base):
    """Firebase Cloud Messaging token for push notifications."""
    __tablename__ = "user_fcm_tokens"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    fcm_token = Column(Text, nullable=False, unique=True)
    device_type = Column(String(50))  # 'android', 'ios', 'web'
    device_id = Column(String(255))  # Device identifier for deduplication
    is_active = Column(Boolean, default=True)  # To soft-delete tokens
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="fcm_tokens")
    
    # Index for faster lookups
    __table_args__ = (
        Index('idx_user_fcm_token', 'user_id', 'fcm_token'),
        Index('idx_fcm_token_active', 'fcm_token', 'is_active'),
    )


class Session(Base):
    """Journal/voice recording session."""
    __tablename__ = "sessions"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    conversation_id = Column(UUID(as_uuid=True), nullable=True)  # For Ask Smriti conversations
    duration_seconds = Column(Integer)
    raw_transcript = Column(Text)
    created_at = Column(DateTime, default=func.now())
    is_processed = Column(Boolean, default=False)
    is_encrypted = Column(Boolean, default=False)  # Track encryption status
    is_user_entry = Column(Boolean, default=True)  # True for user entries, False for AI responses
    
    # Relationships
    user = relationship("User", back_populates="sessions")
    nodes = relationship("Node", back_populates="session")


class Node(Base):
    """Atomic cognitive/emotional unit extracted from a session."""
    __tablename__ = "nodes"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    session_id = Column(UUID(as_uuid=True), ForeignKey("sessions.id"), nullable=False)
    text = Column(Text, nullable=False)
    emotion = Column(Text)
    theme = Column(Text)
    cognition_type = Column(Text)
    embedding = Column(BYTEA)  # For semantic matching, stored as binary data
    created_at = Column(DateTime, default=func.now())
    is_processed = Column(Boolean, default=False)
    is_encrypted = Column(Boolean, default=False)  # Track encryption status
    is_used_in_anchor = Column(Boolean, default=False)  # Track memory anchor status
    
    # Relationships
    user = relationship("User", back_populates="nodes")
    session = relationship("Session", back_populates="nodes")
    from_edges = relationship("Edge", foreign_keys="Edge.from_node", back_populates="from_node_rel")
    to_edges = relationship("Edge", foreign_keys="Edge.to_node", back_populates="to_node_rel")


class Edge(Base):
    """Connection between nodes representing psychological relationship."""
    __tablename__ = "edges"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    from_node = Column(UUID(as_uuid=True), ForeignKey("nodes.id"), nullable=False)
    to_node = Column(UUID(as_uuid=True), ForeignKey("nodes.id"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    edge_type = Column(Text, nullable=False)
    match_strength = Column(Float, nullable=False)
    session_relation = Column(Text, nullable=False)
    explanation = Column(Text)
    created_at = Column(DateTime, default=func.now())
    is_processed = Column(Boolean, default=False)
    
    # Constraints
    __table_args__ = (
        CheckConstraint(
            "edge_type IN ('thought_progression', 'emotion_shift', 'belief_mutation', "
            "'contradiction_loop', 'mixed_transition', 'avoidance_drift', "
            "'recurrence_theme', 'recurrence_emotion', 'recurrence_belief', 'default', "
            "'theme_repetition', 'identity_drift', 'emotional_contradiction', "
            "'belief_contradiction', 'unresolved_loop', 'belief_evolution')",
            name="check_edge_type"
        ),
        CheckConstraint(
            "match_strength >= 0 AND match_strength <= 1",
            name="check_match_strength"
        ),
        CheckConstraint(
            "session_relation IN ('intra_session', 'cross_session')",
            name="check_session_relation"
        ),
    )
    
    # Relationships
    user = relationship("User", back_populates="edges")
    from_node_rel = relationship("Node", foreign_keys=[from_node], back_populates="from_edges")
    to_node_rel = relationship("Node", foreign_keys=[to_node], back_populates="to_edges")



class Reflection(Base):
    """AI-generated insight based on nodes and edges for a user."""
    __tablename__ = "reflections"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    node_ids = Column(ARRAY(UUID(as_uuid=True)), nullable=False)
    edge_ids = Column(ARRAY(UUID(as_uuid=True)), nullable=True)
    generated_text = Column(Text, nullable=False)
    is_encrypted = Column(Boolean, default=False)
    generated_at = Column(DateTime, default=func.now())
    is_reflected = Column(Boolean, default=False)
    is_viewed = Column(Boolean, default=False)
    feedback = Column(Integer, nullable=True)
    confidence_score = Column(Float)
    
    # Constraints
    __table_args__ = (
        CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1",
            name="check_confidence_score"
        ),
    )
    
    # Relationships
    user = relationship("User", back_populates="reflections")


class Feedback(Base):
    """User feedback and suggestions."""
    __tablename__ = "feedback"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    feedback_type = Column(String(50), nullable=False)  # 'suggestion', 'bug', 'compliment'
    subject = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    rating = Column(Integer, nullable=True)  # 1-5 star rating
    contact_email = Column(String(255), nullable=True)  # Optional contact email
    status = Column(String(20), default='new')  # 'new', 'reviewed', 'resolved'
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Constraints
    __table_args__ = (
        CheckConstraint(
            "feedback_type IN ('suggestion', 'bug', 'compliment')",
            name="check_feedback_type"
        ),
        CheckConstraint(
            "rating >= 1 AND rating <= 5",
            name="check_rating_range"
        ),
        CheckConstraint(
            "status IN ('new', 'reviewed', 'resolved')",
            name="check_status_values"
        ),
    )
    
    # Relationships
    user = relationship("User", back_populates="feedback")


class MemoryAnchor(Base):
    """Memory anchors for weekly summaries and patterns."""
    __tablename__ = "memory_anchors"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    tags = Column(ARRAY(Text), nullable=True)  # Thematic tags auto-inferred from summary/insight
    topics = Column(ARRAY(Text), nullable=True)  # Concrete real-world topics (people, places, decisions, activities)
    summary_text = Column(Text, nullable=False)
    insight = Column(Text, nullable=True)
    embedding = Column(BYTEA)  # Vector for AMA matching (summary + insight)
    created_at = Column(DateTime, default=func.now())
    is_encrypted = Column(Boolean, default=False)  # Track encryption status
    
    # Relationships
    user = relationship("User", back_populates="memory_anchors")


class WeeklyInsight(Base):
    """AI-generated weekly insights based on user's journal activity."""
    __tablename__ = "weekly_insights"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    week_start_date = Column(Date, nullable=False)  # Monday of the week this insight covers
    insight_content = Column(Text, nullable=False)  # AI-generated weekly reflection
    created_at = Column(DateTime, default=func.now())
    is_encrypted = Column(Boolean, default=False)  # Track encryption status
    
    # Constraints
    __table_args__ = (
        # Ensure one insight per user per week
        Index('idx_weekly_insights_user_week', 'user_id', 'week_start_date', unique=True),
        Index('idx_weekly_insights_created_at', 'created_at'),
        Index('idx_weekly_insights_user_id', 'user_id'),
    )
    
    # Relationships
    user = relationship("User", back_populates="weekly_insights")


class SelfCareNudge(Base):
    """AI-generated weekly self-care recommendations based on user's patterns."""
    __tablename__ = "self_care_nudges"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    week_start_date = Column(Date, nullable=False)  # Monday of the week this nudge covers
    nudges_data = Column(Text, nullable=False)  # JSON string of nudges array
    weekly_theme = Column(Text, nullable=True)  # Overall theme for the week
    created_at = Column(DateTime, default=func.now())
    is_encrypted = Column(Boolean, default=False)  # Track encryption status
    
    # Constraints
    __table_args__ = (
        # Ensure one nudge set per user per week
        Index('idx_self_care_nudges_user_week', 'user_id', 'week_start_date', unique=True),
        Index('idx_self_care_nudges_created_at', 'created_at'),
        Index('idx_self_care_nudges_user_id', 'user_id'),
    )
    
    # Relationships
    user = relationship("User", back_populates="self_care_nudges")


class MigrationError(Base):
    __tablename__ = "migration_errors"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    session_id = Column(UUID(as_uuid=True), nullable=False)
    error_type = Column(String(100), nullable=False)
    error_message = Column(Text, nullable=False)
    created_at = Column(DateTime, default=func.now())

    __table_args__ = (
        Index('idx_migration_errors_created_at', 'created_at'),
        Index('idx_migration_errors_session_id', 'session_id'),
        Index('idx_migration_errors_user_id', 'user_id'),
    )

class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    token = Column(Text, nullable=False, unique=True)
    expires_at = Column(DateTime, nullable=False)
    issued_at = Column(DateTime, default=func.now())
    is_valid = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())

    user = relationship("User")

    __table_args__ = (
        Index('idx_refresh_tokens_user_id', 'user_id'),
        Index('idx_refresh_tokens_token', 'token'),
        Index('idx_refresh_tokens_expires_at', 'expires_at'),
        {'extend_existing': True},
    )


class UserEntity(Base):
    """Extracted proper nouns (people, places, organizations) from user's journal entries."""
    __tablename__ = "user_entities"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    entity_name = Column(Text, nullable=False)
    entity_type = Column(Text, nullable=True)  # NULL when pending_review, filled after categorization
    first_seen_date = Column(Date, nullable=False)
    status = Column(Text, nullable=False, default='pending_review')  # 'pending_review' or 'confirmed'
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Constraints
    __table_args__ = (
        # Prevent duplicate confirmed entities per user (case-insensitive)
        Index('idx_user_entities_user_name_confirmed', 
              'user_id', 
              func.lower(entity_name),
              unique=True,
              postgresql_where=(Column('status') == 'confirmed')),
        # Fast lookup for pending entities
        Index('idx_user_entities_pending', 'user_id', 'status',
              postgresql_where=(Column('status') == 'pending_review')),
        Index('idx_user_entities_user_id', 'user_id'),
        Index('idx_user_entities_created_at', 'created_at'),
        CheckConstraint("status IN ('pending_review', 'confirmed')", name='check_entity_status'),
    )
    
    # Relationships
    user = relationship("User", back_populates="user_entities")
