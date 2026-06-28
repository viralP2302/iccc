"""add subscription state tracking

Revision ID: c2f4e8a9b731
Revises: b8c3d2e4f901
Create Date: 2026-06-25 23:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c2f4e8a9b731"
down_revision: Union[str, None] = "b8c3d2e4f901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("subscription_registry", sa.Column("state_changed_at", sa.DateTime(), nullable=True))
    op.add_column("subscription_registry", sa.Column("disabled_since_at", sa.DateTime(), nullable=True))
    op.create_index("ix_subscription_registry_state_changed_at", "subscription_registry", ["state_changed_at"])
    op.create_index("ix_subscription_registry_disabled_since_at", "subscription_registry", ["disabled_since_at"])


def downgrade() -> None:
    op.drop_index("ix_subscription_registry_disabled_since_at", table_name="subscription_registry")
    op.drop_index("ix_subscription_registry_state_changed_at", table_name="subscription_registry")
    op.drop_column("subscription_registry", "disabled_since_at")
    op.drop_column("subscription_registry", "state_changed_at")
