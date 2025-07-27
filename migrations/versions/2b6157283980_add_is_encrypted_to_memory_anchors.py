"""add_is_encrypted_to_memory_anchors

Revision ID: 2b6157283980
Revises: c348d8301526
Create Date: 2025-07-27 06:06:52.368932

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2b6157283980'
down_revision: Union[str, None] = 'c348d8301526'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add is_encrypted column to memory_anchors table."""
    op.add_column('memory_anchors', 
                  sa.Column('is_encrypted', sa.Boolean, default=False, nullable=True))
    
    # Set default value for existing rows (if any)
    op.execute("UPDATE memory_anchors SET is_encrypted = false WHERE is_encrypted IS NULL")
    
    # Make column not nullable after setting defaults
    op.alter_column('memory_anchors', 'is_encrypted', nullable=False)


def downgrade() -> None:
    """Remove is_encrypted column from memory_anchors table."""
    op.drop_column('memory_anchors', 'is_encrypted')
