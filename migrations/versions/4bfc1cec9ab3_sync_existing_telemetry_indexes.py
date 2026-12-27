"""sync existing telemetry indexes

Revision ID: 4bfc1cec9ab3
Revises:
Create Date: 2026-12-27 05:28:36.952095

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4bfc1cec9ab3'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Establish the existing database schema baseline."""
    pass


def downgrade() -> None:
    """No schema changes to reverse."""
    pass