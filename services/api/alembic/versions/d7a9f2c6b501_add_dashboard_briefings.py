"""add dashboard briefings

Revision ID: d7a9f2c6b501
Revises: a81f9c3d4e20
Create Date: 2026-06-11 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "d7a9f2c6b501"
down_revision: Union[str, None] = "a81f9c3d4e20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dashboard_briefings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("manager_upn", sa.String(length=255), nullable=False),
        sa.Column("briefing_text", sa.Text(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("manager_upn"),
    )


def downgrade() -> None:
    op.drop_table("dashboard_briefings")
