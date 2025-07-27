"""rename_is_memory_anchor_to_is_used_in_anchor

Revision ID: b6189b0a788a
Revises: 5d4d57860864
Create Date: 2025-07-27 05:56:15.241402

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b6189b0a788a'
down_revision: Union[str, None] = '5d4d57860864'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Rename is_memory_anchor column to is_used_in_anchor in nodes table."""
    # Rename the column
    op.alter_column('nodes', 'is_memory_anchor', 
                   new_column_name='is_used_in_anchor')


def downgrade() -> None:
    """Rename is_used_in_anchor column back to is_memory_anchor in nodes table."""
    # Rename the column back
    op.alter_column('nodes', 'is_used_in_anchor', 
                   new_column_name='is_memory_anchor')
