
"""enforce telemetry collector customer ownership

Revision ID: e25e6d92fd67
Revises: 6e3e0e14fa1e
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e25e6d92fd67"
down_revision: Union[str, Sequence[str], None] = "6e3e0e14fa1e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    # 1. Add a composite unique constraint to collectors.
    # collector_id is already a primary key, but PostgreSQL
    # requires a matching unique constraint for the composite FK.

    op.create_unique_constraint(
        "uq_collectors_collector_customer",
        "collectors",
        ["collector_id", "customer_id"]
    )

    # 2. Add a composite foreign key to telemetry_metrics.
    # collector_id remains nullable, preserving historical
    # records that do not have an associated collector.

    op.create_foreign_key(
        "fk_telemetry_metrics_collector_customer",
        "telemetry_metrics",
        "collectors",
        ["collector_id", "customer_id"],
        ["collector_id", "customer_id"]
    )


def downgrade() -> None:

    # Remove the composite foreign key first.
    op.drop_constraint(
        "fk_telemetry_metrics_collector_customer",
        "telemetry_metrics",
        type_="foreignkey"
    )

    # Then remove the composite unique constraint.
    op.drop_constraint(
        "uq_collectors_collector_customer",
        "collectors",
        type_="unique"
    )
