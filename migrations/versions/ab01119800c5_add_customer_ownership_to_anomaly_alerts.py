
"""add customer ownership to anomaly alerts

Revision ID: ab01119800c5
Revises: c939f16155e3
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'ab01119800c5'
down_revision: Union[str, Sequence[str], None] = 'c939f16155e3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    # 1. Add customer_id temporarily as nullable.
    op.add_column(
        'anomaly_alerts',
        sa.Column('customer_id', sa.String(length=64), nullable=True)
    )

    # 2. Assign existing alerts to the development customer.
    op.execute("""
        UPDATE anomaly_alerts
        SET customer_id = 'dev-customer-001'
        WHERE customer_id IS NULL
    """)

    # 3. Make customer_id mandatory.
    op.alter_column(
        'anomaly_alerts',
        'customer_id',
        existing_type=sa.String(length=64),
        nullable=False
    )

    # 4. Add the foreign key.
    op.create_foreign_key(
        'fk_anomaly_alerts_customer_id',
        'anomaly_alerts',
        'customers',
        ['customer_id'],
        ['customer_id']
    )

    # 5. Add the index.
    op.create_index(
        'ix_anomaly_alerts_customer_id',
        'anomaly_alerts',
        ['customer_id'],
        unique=False
    )


def downgrade() -> None:

    op.drop_index(
        'ix_anomaly_alerts_customer_id',
        table_name='anomaly_alerts'
    )

    op.drop_constraint(
        'fk_anomaly_alerts_customer_id',
        'anomaly_alerts',
        type_='foreignkey'
    )

    op.drop_column('anomaly_alerts', 'customer_id')
