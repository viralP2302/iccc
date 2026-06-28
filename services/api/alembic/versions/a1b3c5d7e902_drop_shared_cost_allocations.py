"""drop shared_cost_allocations table (chargeback feature removed)

Revision ID: a1b3c5d7e902
Revises: f8a2c4d6e571
Create Date: 2026-06-28 00:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b3c5d7e902"
down_revision: Union[str, None] = "f8a2c4d6e571"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_index("ix_shared_cost_allocations_computed_at", table_name="shared_cost_allocations")
    op.drop_index("ix_shared_cost_allocations_target_department", table_name="shared_cost_allocations")
    op.drop_index("ix_shared_cost_allocations_target_subscription_id", table_name="shared_cost_allocations")
    op.drop_index("ix_shared_cost_allocations_host_subscription_id", table_name="shared_cost_allocations")
    op.drop_index("ix_shared_cost_allocations_workspace_id", table_name="shared_cost_allocations")
    op.drop_table("shared_cost_allocations")


def downgrade() -> None:
    op.create_table(
        "shared_cost_allocations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("workspace_name", sa.String(), nullable=True),
        sa.Column("host_subscription_id", sa.String(length=64), nullable=True),
        sa.Column("target_subscription_id", sa.String(length=64), nullable=True),
        sa.Column("target_subscription_name", sa.String(), nullable=True),
        sa.Column("target_department", sa.String(length=100), nullable=True),
        sa.Column("gb_month", sa.Numeric(18, 4), nullable=True),
        sa.Column("share", sa.Numeric(9, 8), nullable=False, server_default="0"),
        sa.Column("is_unattributed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sample_days", sa.Integer(), nullable=True),
        sa.Column("computed_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "target_subscription_id", name="uq_shared_alloc_workspace_target"),
    )
    op.create_index("ix_shared_cost_allocations_workspace_id", "shared_cost_allocations", ["workspace_id"])
    op.create_index("ix_shared_cost_allocations_host_subscription_id", "shared_cost_allocations", ["host_subscription_id"])
    op.create_index("ix_shared_cost_allocations_target_subscription_id", "shared_cost_allocations", ["target_subscription_id"])
    op.create_index("ix_shared_cost_allocations_target_department", "shared_cost_allocations", ["target_department"])
    op.create_index("ix_shared_cost_allocations_computed_at", "shared_cost_allocations", ["computed_at"])
