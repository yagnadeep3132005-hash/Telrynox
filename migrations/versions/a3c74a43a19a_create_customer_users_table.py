
"""create customer users table

Revision ID: a3c74a43a19a
Revises: 56ed86ae778a
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a3c74a43a19a"
down_revision: Union[str, Sequence[str], None] = "56ed86ae778a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create users table if it does not exist."""

    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if "users" in inspector.get_table_names():
        return

    op.create_table(
        "users",
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("customer_id", sa.String(64), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("role", sa.String(30), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.customer_id"],
            name="users_customer_id_fkey"
        ),
        sa.PrimaryKeyConstraint("user_id", name="users_pkey"),
        sa.UniqueConstraint(
            "customer_id",
            "email",
            name="uq_users_customer_email"
        )
    )

    op.create_index(
        "ix_users_customer_id",
        "users",
        ["customer_id"],
        unique=False
    )


def downgrade() -> None:
    """Preserve the users table."""
    pass
