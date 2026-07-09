"""add privileged_pim to app_review_items

Revision ID: d6f8a0b2c357
Revises: c5e7f9a1b246
Create Date: 2026-07-02 12:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d6f8a0b2c357"
down_revision: Union[str, None] = "c5e7f9a1b246"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "app_review_items",
        sa.Column("privileged_pim", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_app_review_items_privileged_pim", "app_review_items", ["privileged_pim"])


def downgrade() -> None:
    op.drop_index("ix_app_review_items_privileged_pim", table_name="app_review_items")
    op.drop_column("app_review_items", "privileged_pim")
