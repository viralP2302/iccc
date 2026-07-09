"""add approver fields to app_review items + group member decisions

Revision ID: f8b0c2d4e579
Revises: e7a9c1b3d468
Create Date: 2026-07-02 13:15:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f8b0c2d4e579"
down_revision: Union[str, None] = "e7a9c1b3d468"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("app_review_items", sa.Column("approver_email", sa.String(length=255), nullable=True))
    op.add_column("app_review_items", sa.Column("approver_name", sa.String(length=255), nullable=True))
    op.add_column(
        "app_review_group_member_decisions",
        sa.Column("approver_email", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "app_review_group_member_decisions",
        sa.Column("approver_name", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("app_review_group_member_decisions", "approver_name")
    op.drop_column("app_review_group_member_decisions", "approver_email")
    op.drop_column("app_review_items", "approver_name")
    op.drop_column("app_review_items", "approver_email")
