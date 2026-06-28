"""add cost_fact analytics table

Revision ID: f7a1d3c5e920
Revises: e4b9c2d1f038
Create Date: 2026-06-26 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f7a1d3c5e920"
down_revision: Union[str, None] = "e4b9c2d1f038"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "cost_fact",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("scope_id", sa.String(), nullable=False),
        sa.Column("subscription_id", sa.String(length=64), nullable=True),
        sa.Column("dimension", sa.String(length=32), nullable=False),
        sa.Column("dimension_value", sa.String(length=255), nullable=False),
        sa.Column("cost_usd", sa.Numeric(18, 4), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False),
        sa.Column("billing_period", sa.Date(), nullable=False),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "scope_type",
            "scope_id",
            "dimension",
            "dimension_value",
            "snapshot_date",
            name="uq_cost_fact_scope_dimension_snapshot",
        ),
    )
    op.create_index("ix_cost_fact_scope_type", "cost_fact", ["scope_type"])
    op.create_index("ix_cost_fact_scope_id", "cost_fact", ["scope_id"])
    op.create_index("ix_cost_fact_subscription_id", "cost_fact", ["subscription_id"])
    op.create_index("ix_cost_fact_dimension", "cost_fact", ["dimension"])
    op.create_index("ix_cost_fact_billing_period", "cost_fact", ["billing_period"])
    op.create_index("ix_cost_fact_snapshot_date", "cost_fact", ["snapshot_date"])
    op.create_index("ix_cost_fact_fetched_at", "cost_fact", ["fetched_at"])


def downgrade() -> None:
    op.drop_index("ix_cost_fact_fetched_at", table_name="cost_fact")
    op.drop_index("ix_cost_fact_snapshot_date", table_name="cost_fact")
    op.drop_index("ix_cost_fact_billing_period", table_name="cost_fact")
    op.drop_index("ix_cost_fact_dimension", table_name="cost_fact")
    op.drop_index("ix_cost_fact_subscription_id", table_name="cost_fact")
    op.drop_index("ix_cost_fact_scope_id", table_name="cost_fact")
    op.drop_index("ix_cost_fact_scope_type", table_name="cost_fact")
    op.drop_table("cost_fact")
