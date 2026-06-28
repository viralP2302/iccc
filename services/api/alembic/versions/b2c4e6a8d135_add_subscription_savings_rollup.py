"""add subscription waste/savings rollup columns

Revision ID: b2c4e6a8d135
Revises: f7a1d3c5e920
Create Date: 2026-06-26 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c4e6a8d135"
down_revision: Union[str, None] = "f7a1d3c5e920"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("subscription_registry", sa.Column("potential_savings_usd", sa.Numeric(18, 4), nullable=True))
    op.add_column("subscription_registry", sa.Column("waste_resource_count", sa.Integer(), nullable=True))
    op.add_column("subscription_registry", sa.Column("waste_analyzed_at", sa.DateTime(), nullable=True))
    op.create_index(
        "ix_subscription_registry_waste_analyzed_at",
        "subscription_registry",
        ["waste_analyzed_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_subscription_registry_waste_analyzed_at", table_name="subscription_registry")
    op.drop_column("subscription_registry", "waste_analyzed_at")
    op.drop_column("subscription_registry", "waste_resource_count")
    op.drop_column("subscription_registry", "potential_savings_usd")
