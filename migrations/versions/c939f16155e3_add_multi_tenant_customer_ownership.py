
"""add multi tenant customer ownership

Revision ID: c939f16155e3
Revises: 4bfc1cec9ab3
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c939f16155e3"
down_revision: Union[str, Sequence[str], None] = "4bfc1cec9ab3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    # The customers table already exists and has been verified.
    # Do not recreate it.

    # 1. Add nullable ownership columns.
    op.add_column(
        "telemetry_metrics",
        sa.Column("customer_id", sa.String(64), nullable=True)
    )

    op.add_column(
        "telemetry_metrics",
        sa.Column("collector_id", sa.String(100), nullable=True)
    )

    # 2. Create the development customer.
    op.execute(
        sa.text("""
            INSERT INTO customers (customer_id, name)
            VALUES (
                'dev-customer-001',
                'Telrynox Development'
            )
        """)
    )

    # 3. Assign existing telemetry records.
    op.execute(
        sa.text("""
            UPDATE telemetry_metrics
            SET customer_id = 'dev-customer-001'
            WHERE customer_id IS NULL
        """)
    )

    # 4. Make customer ownership mandatory.
    op.alter_column(
        "telemetry_metrics",
        "customer_id",
        existing_type=sa.String(64),
        nullable=False
    )

    # 5. Add foreign key.
    op.create_foreign_key(
        "fk_telemetry_metrics_customer_id",
        "telemetry_metrics",
        "customers",
        ["customer_id"],
        ["customer_id"]
    )

    # 6. Add indexes.
    op.create_index(
        "ix_telemetry_metrics_customer_id",
        "telemetry_metrics",
        ["customer_id"],
        unique=False
    )

    op.create_index(
        "ix_telemetry_metrics_collector_id",
        "telemetry_metrics",
        ["collector_id"],
        unique=False
    )


def downgrade() -> None:

    op.drop_index(
        "ix_telemetry_metrics_collector_id",
        table_name="telemetry_metrics"
    )

    op.drop_index(
        "ix_telemetry_metrics_customer_id",
        table_name="telemetry_metrics"
    )

    op.drop_constraint(
        "fk_telemetry_metrics_customer_id",
        "telemetry_metrics",
        type_="foreignkey"
    )

    op.drop_column("telemetry_metrics", "collector_id")
    op.drop_column("telemetry_metrics", "customer_id")

    # Keep the customers table.
    # It existed before this migration.
