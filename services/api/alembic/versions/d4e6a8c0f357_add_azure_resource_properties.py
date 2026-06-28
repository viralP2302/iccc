"""add properties json to azure_resources

Revision ID: d4e6a8c0f357
Revises: c3d5f7b9e246
Create Date: 2026-06-27 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d4e6a8c0f357"
down_revision: Union[str, None] = "c3d5f7b9e246"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("azure_resources", sa.Column("properties", postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column("azure_resources", "properties")
