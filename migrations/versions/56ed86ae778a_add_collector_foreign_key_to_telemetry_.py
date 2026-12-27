
"""add collector foreign key to telemetry metrics

Revision ID: 56ed86ae778a
Revises: c0e23d26944f
"""

from typing import Sequence, Union

from alembic import op

revision: str = "56ed86ae778a"
down_revision: Union[str, Sequence[str], None] = "c0e23d26944f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add collector foreign key to telemetry metrics."""
    op.create_foreign_key(
        "fk_telemetry_metrics_collector_id",
        "telemetry_metrics",
        "collectors",
        ["collector_id"],
        ["collector_id"],
    )


def downgrade() -> None:
    """Remove collector foreign key."""
    op.drop_constraint(
        "fk_telemetry_metrics_collector_id",
        "telemetry_metrics",
        type_="foreignkey",
    )
