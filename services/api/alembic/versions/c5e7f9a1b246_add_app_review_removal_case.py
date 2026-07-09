"""add removal_case_number to app_review_apps

Revision ID: c5e7f9a1b246
Revises: b4d6f8a0e135
Create Date: 2026-07-01 12:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c5e7f9a1b246"
down_revision: Union[str, None] = "b4d6f8a0e135"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("app_review_apps", sa.Column("removal_case_number", sa.String(length=50), nullable=True))
    op.create_index("ix_app_review_apps_removal_case_number", "app_review_apps", ["removal_case_number"])


def downgrade() -> None:
    op.drop_index("ix_app_review_apps_removal_case_number", table_name="app_review_apps")
    op.drop_column("app_review_apps", "removal_case_number")
