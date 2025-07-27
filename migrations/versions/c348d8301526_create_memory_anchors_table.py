"""create_memory_anchors_table

Revision ID: c348d8301526
Revises: b6189b0a788a
Create Date: 2025-07-27 06:04:52.804620

"""
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'c348d8301526'
down_revision: Union[str, None] = 'b6189b0a788a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create memory_anchors table."""
    op.create_table(
        'memory_anchors',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=uuid.uuid4),
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('theme', sa.Text, nullable=False),
        sa.Column('summary_text', sa.Text, nullable=False),
        sa.Column('insight', sa.Text, nullable=True),
        sa.Column('embedding', sa.LargeBinary, nullable=True),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    """Drop memory_anchors table."""
    op.drop_table('memory_anchors')
