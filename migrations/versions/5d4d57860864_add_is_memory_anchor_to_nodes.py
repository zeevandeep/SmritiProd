"""add_is_memory_anchor_to_nodes

Revision ID: 5d4d57860864
Revises: b1a1184a0bac
Create Date: 2025-07-27 05:45:05.768792

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5d4d57860864'
down_revision: Union[str, None] = 'b1a1184a0bac'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Add is_memory_anchor column to nodes table with default value false
    op.add_column('nodes', sa.Column('is_memory_anchor', sa.Boolean(), nullable=True, default=False))
    
    # Update all existing nodes to have is_memory_anchor = false
    op.execute("UPDATE nodes SET is_memory_anchor = false WHERE is_memory_anchor IS NULL")
    
    # Make the column non-nullable after setting values
    op.alter_column('nodes', 'is_memory_anchor', nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    # Remove the is_memory_anchor column
    op.drop_column('nodes', 'is_memory_anchor')
