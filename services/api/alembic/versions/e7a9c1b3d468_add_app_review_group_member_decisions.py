"""add app_review_group_member_decisions

Revision ID: e7a9c1b3d468
Revises: d6f8a0b2c357
Create Date: 2026-07-02 12:40:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PGUUID


# revision identifiers, used by Alembic.
revision: str = "e7a9c1b3d468"
down_revision: Union[str, None] = "d6f8a0b2c357"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "app_review_group_member_decisions",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column(
            "campaign_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("app_review_campaigns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "app_review_app_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("app_review_apps.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "group_item_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("app_review_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("member_id", sa.String(length=64), nullable=False),
        sa.Column("member_display_name", sa.String(length=255), nullable=False),
        sa.Column("member_email", sa.String(length=255), nullable=True),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_by_email", sa.String(length=255), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("remediation_case_number", sa.String(length=50), nullable=True),
        sa.Column("remediation_executed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("group_item_id", "member_id", name="uq_app_review_member_decision"),
    )
    op.create_index(
        "ix_app_review_group_member_decisions_campaign_id",
        "app_review_group_member_decisions",
        ["campaign_id"],
    )
    op.create_index(
        "ix_app_review_group_member_decisions_app_review_app_id",
        "app_review_group_member_decisions",
        ["app_review_app_id"],
    )
    op.create_index(
        "ix_app_review_group_member_decisions_group_item_id",
        "app_review_group_member_decisions",
        ["group_item_id"],
    )
    op.create_index(
        "ix_app_review_group_member_decisions_member_id",
        "app_review_group_member_decisions",
        ["member_id"],
    )
    op.create_index(
        "ix_app_review_group_member_decisions_decision",
        "app_review_group_member_decisions",
        ["decision"],
    )
    op.create_index(
        "ix_app_review_group_member_decisions_remediation_case_number",
        "app_review_group_member_decisions",
        ["remediation_case_number"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_app_review_group_member_decisions_remediation_case_number",
        table_name="app_review_group_member_decisions",
    )
    op.drop_index(
        "ix_app_review_group_member_decisions_decision",
        table_name="app_review_group_member_decisions",
    )
    op.drop_index(
        "ix_app_review_group_member_decisions_member_id",
        table_name="app_review_group_member_decisions",
    )
    op.drop_index(
        "ix_app_review_group_member_decisions_group_item_id",
        table_name="app_review_group_member_decisions",
    )
    op.drop_index(
        "ix_app_review_group_member_decisions_app_review_app_id",
        table_name="app_review_group_member_decisions",
    )
    op.drop_index(
        "ix_app_review_group_member_decisions_campaign_id",
        table_name="app_review_group_member_decisions",
    )
    op.drop_table("app_review_group_member_decisions")
