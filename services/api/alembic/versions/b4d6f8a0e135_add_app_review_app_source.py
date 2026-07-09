"""add app_source classification to app_review_apps

Revision ID: b4d6f8a0e135
Revises: a3c5e7f9d024
Create Date: 2026-07-01 11:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b4d6f8a0e135"
down_revision: Union[str, None] = "a3c5e7f9d024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("app_review_apps", sa.Column("app_source", sa.String(length=16), nullable=True))
    op.create_index("ix_app_review_apps_app_source", "app_review_apps", ["app_source"])


def downgrade() -> None:
    op.drop_index("ix_app_review_apps_app_source", table_name="app_review_apps")
    op.drop_column("app_review_apps", "app_source")
