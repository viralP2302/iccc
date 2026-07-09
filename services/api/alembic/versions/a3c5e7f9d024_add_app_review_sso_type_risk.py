"""add sso_type + risk fields to app_review_apps

Revision ID: a3c5e7f9d024
Revises: f2a4c6e8b013
Create Date: 2026-07-01 10:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "a3c5e7f9d024"
down_revision: Union[str, None] = "f2a4c6e8b013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("app_review_apps", sa.Column("sso_type", sa.String(length=32), nullable=True))
    op.add_column(
        "app_review_apps",
        sa.Column("risk_flags", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "app_review_apps",
        sa.Column("risk_level", sa.String(length=16), nullable=False, server_default="none"),
    )
    op.create_index("ix_app_review_apps_sso_type", "app_review_apps", ["sso_type"])
    op.create_index("ix_app_review_apps_risk_level", "app_review_apps", ["risk_level"])


def downgrade() -> None:
    op.drop_index("ix_app_review_apps_risk_level", table_name="app_review_apps")
    op.drop_index("ix_app_review_apps_sso_type", table_name="app_review_apps")
    op.drop_column("app_review_apps", "risk_level")
    op.drop_column("app_review_apps", "risk_flags")
    op.drop_column("app_review_apps", "sso_type")
