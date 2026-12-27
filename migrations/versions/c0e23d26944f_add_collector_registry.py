"""add collector registry

Revision ID: c0e23d26944f
Revises: ab01119800c5
Create Date: 2026-12-27 15:01:41.277470

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c0e23d26944f'
down_revision: Union[str, Sequence[str], None] = 'ab01119800c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None




def upgrade() -> None:
    """Create collectors table if it does not exist."""

    if not op.get_context().as_sql:
        bind = op.get_bind()
        inspector = sa.inspect(bind)

        if "collectors" in inspector.get_table_names():
            return

    op.create_table(
        "collectors",
        sa.Column(
            "collector_id",
            sa.String(length=100),
            nullable=False
        ),
        sa.Column(
            "customer_id",
            sa.String(length=64),
            nullable=False
        ),
        sa.Column(
            "name",
            sa.String(length=255),
            nullable=False
        ),
        sa.Column(
            "api_key_hash",
            sa.String(length=64),
            nullable=False
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.customer_id"],
            name="collectors_customer_id_fkey"
        ),
        sa.PrimaryKeyConstraint(
            "collector_id",
            name="collectors_pkey"
        ),
        sa.UniqueConstraint(
            "api_key_hash",
            name="collectors_api_key_hash_key"
        )
    )

    op.create_index(
        "ix_collectors_customer_id",
        "collectors",
        ["customer_id"],
        unique=False
    )


def downgrade() -> None:
    """Preserve the collector registry."""
    pass
