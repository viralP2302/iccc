"""add created_at to azure_resources

Revision ID: c3d5f7b9e246
Revises: b2c4e6a8d135
Create Date: 2026-06-26 00:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c3d5f7b9e246"
down_revision: Union[str, None] = "b2c4e6a8d135"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("azure_resources", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("azure_resources", "created_at")
