"""add access review tables

Revision ID: e4f6a8b2c901
Revises: d7a9f2c6b501
Create Date: 2026-06-16 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "e4f6a8b2c901"
down_revision: Union[str, None] = "d7a9f2c6b501"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "access_review_campaigns",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("scope_type", sa.String(length=50), nullable=False, server_default="all"),
        sa.Column("scope_value", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("due_date", sa.DateTime(), nullable=True),
        sa.Column("created_by_email", sa.String(length=255), nullable=False),
        sa.Column("created_by_name", sa.String(length=255), nullable=False),
        sa.Column("launched_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_access_review_campaigns_scope_type", "access_review_campaigns", ["scope_type"])
    op.create_index("ix_access_review_campaigns_status", "access_review_campaigns", ["status"])

    op.create_table(
        "access_review_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reviewer_email", sa.String(length=255), nullable=False),
        sa.Column("reviewer_name", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="pending"),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("reminder_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_reminded_at", sa.DateTime(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["campaign_id"], ["access_review_campaigns.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("campaign_id", "reviewer_email", name="uq_access_review_assignment_reviewer"),
    )
    op.create_index("ix_access_review_assignments_campaign_id", "access_review_assignments", ["campaign_id"])
    op.create_index("ix_access_review_assignments_reviewer_email", "access_review_assignments", ["reviewer_email"])
    op.create_index("ix_access_review_assignments_status", "access_review_assignments", ["status"])

    op.create_table(
        "access_review_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assignment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_access_request_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewee_email", sa.String(length=255), nullable=False),
        sa.Column("reviewee_name", sa.String(length=255), nullable=False),
        sa.Column("application", sa.String(length=255), nullable=False),
        sa.Column("permission_level", sa.String(length=255), nullable=True),
        sa.Column("access_source", sa.String(length=100), nullable=False, server_default="access_request"),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("ai_suggestion", sa.String(length=50), nullable=False, server_default="keep"),
        sa.Column("ai_reason", sa.Text(), nullable=False),
        sa.Column("decision", sa.String(length=50), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("revoke_case_number", sa.String(length=50), nullable=True),
        sa.Column("revoke_executed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["assignment_id"], ["access_review_assignments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["campaign_id"], ["access_review_campaigns.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_access_review_items_ai_suggestion", "access_review_items", ["ai_suggestion"])
    op.create_index("ix_access_review_items_application", "access_review_items", ["application"])
    op.create_index("ix_access_review_items_assignment_id", "access_review_items", ["assignment_id"])
    op.create_index("ix_access_review_items_campaign_id", "access_review_items", ["campaign_id"])
    op.create_index("ix_access_review_items_decision", "access_review_items", ["decision"])
    op.create_index("ix_access_review_items_revoke_case_number", "access_review_items", ["revoke_case_number"])
    op.create_index("ix_access_review_items_reviewee_email", "access_review_items", ["reviewee_email"])
    op.create_index("ix_access_review_items_reviewee_name", "access_review_items", ["reviewee_name"])


def downgrade() -> None:
    op.drop_index("ix_access_review_items_reviewee_name", table_name="access_review_items")
    op.drop_index("ix_access_review_items_reviewee_email", table_name="access_review_items")
    op.drop_index("ix_access_review_items_revoke_case_number", table_name="access_review_items")
    op.drop_index("ix_access_review_items_decision", table_name="access_review_items")
    op.drop_index("ix_access_review_items_campaign_id", table_name="access_review_items")
    op.drop_index("ix_access_review_items_assignment_id", table_name="access_review_items")
    op.drop_index("ix_access_review_items_application", table_name="access_review_items")
    op.drop_index("ix_access_review_items_ai_suggestion", table_name="access_review_items")
    op.drop_table("access_review_items")
    op.drop_index("ix_access_review_assignments_status", table_name="access_review_assignments")
    op.drop_index("ix_access_review_assignments_reviewer_email", table_name="access_review_assignments")
    op.drop_index("ix_access_review_assignments_campaign_id", table_name="access_review_assignments")
    op.drop_table("access_review_assignments")
    op.drop_index("ix_access_review_campaigns_status", table_name="access_review_campaigns")
    op.drop_index("ix_access_review_campaigns_scope_type", table_name="access_review_campaigns")
    op.drop_table("access_review_campaigns")
