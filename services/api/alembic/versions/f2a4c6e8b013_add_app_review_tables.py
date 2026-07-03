"""add application review tables (app_review_campaigns/apps/items)

Revision ID: f2a4c6e8b013
Revises: d1f3b5a7c920
Create Date: 2026-06-30 16:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "f2a4c6e8b013"
down_revision: Union[str, None] = "d1f3b5a7c920"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "app_review_campaigns",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("app_scope", sa.String(length=32), nullable=False, server_default="sso_enabled"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="building"),
        sa.Column("created_by_email", sa.String(length=255), nullable=False),
        sa.Column("created_by_name", sa.String(length=255), nullable=False),
        sa.Column("due_date", sa.DateTime(), nullable=True),
        sa.Column("app_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("snapshot_started_at", sa.DateTime(), nullable=True),
        sa.Column("snapshot_completed_at", sa.DateTime(), nullable=True),
        sa.Column("snapshot_error", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_app_review_campaigns_app_scope", "app_review_campaigns", ["app_scope"])
    op.create_index("ix_app_review_campaigns_status", "app_review_campaigns", ["status"])

    op.create_table(
        "app_review_apps",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sp_object_id", sa.String(length=64), nullable=False),
        sa.Column("app_id", sa.String(length=64), nullable=True),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("sso_mode", sa.String(length=64), nullable=True),
        sa.Column("account_enabled", sa.Boolean(), nullable=True),
        sa.Column("owners_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("owner_resolved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("direct_user_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("group_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("decided_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["campaign_id"], ["app_review_campaigns.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_app_review_apps_campaign_id", "app_review_apps", ["campaign_id"])
    op.create_index("ix_app_review_apps_sp_object_id", "app_review_apps", ["sp_object_id"])
    op.create_index("ix_app_review_apps_display_name", "app_review_apps", ["display_name"])
    op.create_index("ix_app_review_apps_status", "app_review_apps", ["status"])

    op.create_table(
        "app_review_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("app_review_app_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("principal_type", sa.String(length=16), nullable=False),
        sa.Column("principal_id", sa.String(length=64), nullable=True),
        sa.Column("principal_display_name", sa.String(length=255), nullable=False),
        sa.Column("principal_email", sa.String(length=255), nullable=True),
        sa.Column("app_role_id", sa.String(length=64), nullable=True),
        sa.Column("app_role_name", sa.String(length=255), nullable=True),
        sa.Column("access_type", sa.String(length=32), nullable=False, server_default="direct_user"),
        sa.Column("assignment_id", sa.String(length=128), nullable=True),
        sa.Column("group_member_count", sa.Integer(), nullable=True),
        sa.Column("decision", sa.String(length=32), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("move_target_group", sa.String(length=255), nullable=True),
        sa.Column("decided_by_email", sa.String(length=255), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("remediation_case_number", sa.String(length=50), nullable=True),
        sa.Column("remediation_executed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["app_review_app_id"], ["app_review_apps.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["campaign_id"], ["app_review_campaigns.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_app_review_items_campaign_id", "app_review_items", ["campaign_id"])
    op.create_index("ix_app_review_items_app_review_app_id", "app_review_items", ["app_review_app_id"])
    op.create_index("ix_app_review_items_principal_type", "app_review_items", ["principal_type"])
    op.create_index("ix_app_review_items_access_type", "app_review_items", ["access_type"])
    op.create_index("ix_app_review_items_decision", "app_review_items", ["decision"])
    op.create_index("ix_app_review_items_remediation_case_number", "app_review_items", ["remediation_case_number"])


def downgrade() -> None:
    op.drop_index("ix_app_review_items_remediation_case_number", table_name="app_review_items")
    op.drop_index("ix_app_review_items_decision", table_name="app_review_items")
    op.drop_index("ix_app_review_items_access_type", table_name="app_review_items")
    op.drop_index("ix_app_review_items_principal_type", table_name="app_review_items")
    op.drop_index("ix_app_review_items_app_review_app_id", table_name="app_review_items")
    op.drop_index("ix_app_review_items_campaign_id", table_name="app_review_items")
    op.drop_table("app_review_items")
    op.drop_index("ix_app_review_apps_status", table_name="app_review_apps")
    op.drop_index("ix_app_review_apps_display_name", table_name="app_review_apps")
    op.drop_index("ix_app_review_apps_sp_object_id", table_name="app_review_apps")
    op.drop_index("ix_app_review_apps_campaign_id", table_name="app_review_apps")
    op.drop_table("app_review_apps")
    op.drop_index("ix_app_review_campaigns_status", table_name="app_review_campaigns")
    op.drop_index("ix_app_review_campaigns_app_scope", table_name="app_review_campaigns")
    op.drop_table("app_review_campaigns")
