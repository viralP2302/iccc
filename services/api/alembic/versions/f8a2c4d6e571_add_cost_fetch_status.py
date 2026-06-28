"""add cost_fetch_status + cost_fetched_at to subscription_registry

Revision ID: f8a2c4d6e571
Revises: e5f7b9d1a468
Create Date: 2026-06-27 15:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f8a2c4d6e571"
down_revision: Union[str, None] = "e5f7b9d1a468"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("subscription_registry", sa.Column("cost_fetch_status", sa.String(length=20), nullable=True))
    op.add_column("subscription_registry", sa.Column("cost_fetched_at", sa.DateTime(), nullable=True))
    op.create_index(
        "ix_subscription_registry_cost_fetched_at",
        "subscription_registry",
        ["cost_fetched_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_subscription_registry_cost_fetched_at", table_name="subscription_registry")
    op.drop_column("subscription_registry", "cost_fetched_at")
    op.drop_column("subscription_registry", "cost_fetch_status")
