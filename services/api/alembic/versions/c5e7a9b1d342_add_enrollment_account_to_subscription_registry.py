"""add enrollment account name to subscription registry

Revision ID: c5e7a9b1d342
Revises: a1b3c5d7e902
Create Date: 2026-06-29 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c5e7a9b1d342"
down_revision: Union[str, None] = "a1b3c5d7e902"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "subscription_registry",
        sa.Column("enrollment_account_name", sa.String(255), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("subscription_registry", "enrollment_account_name")
