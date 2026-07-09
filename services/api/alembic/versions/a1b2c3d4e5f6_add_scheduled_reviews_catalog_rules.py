"""add app catalog, review schedules, schedule runs, security rules + classification

Revision ID: a1b2c3d4e5f6
Revises: f8b0c2d4e579
Create Date: 2026-07-02 14:30:00.000000

"""

from datetime import datetime
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID


# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "f8b0c2d4e579"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Curated default security-checklist rules. Security admins can retune these later.
SEED_RULES = [
    {
        "key": "disabled_with_access",
        "label": "Disabled app still has access",
        "description": "The app is disabled in Entra but still has users or groups assigned.",
        "enabled": True,
        "severity": "high",
        "outcome": "flag",
        "threshold": None,
    },
    {
        "key": "privileged_role",
        "label": "Privileged app role assigned directly",
        "description": "A direct user holds a privileged (admin/write/manage) app role.",
        "enabled": True,
        "severity": "high",
        "outcome": "flag",
        "threshold": None,
    },
    {
        "key": "many_direct_users",
        "label": "High number of direct users",
        "description": "The app has more than the threshold of direct user assignments (access sprawl).",
        "enabled": True,
        "severity": "medium",
        "outcome": "flag",
        "threshold": 50,
    },
    {
        "key": "no_owner",
        "label": "No owner assigned",
        "description": "No owner is resolved for this non-Microsoft app; accountability is unclear.",
        "enabled": True,
        "severity": "medium",
        "outcome": "manual",
        "threshold": None,
    },
    {
        "key": "direct_users_on_sso",
        "label": "Direct users on an SSO app",
        "description": "SSO is configured but users are assigned directly instead of via groups.",
        "enabled": True,
        "severity": "medium",
        "outcome": "manual",
        "threshold": None,
    },
]


def upgrade() -> None:
    # --- classification columns on app_review_apps ---
    op.add_column("app_review_apps", sa.Column("classification", sa.String(length=16), nullable=True))
    op.add_column("app_review_apps", sa.Column("classification_reasons", JSONB, nullable=True))
    op.create_index("ix_app_review_apps_classification", "app_review_apps", ["classification"])

    # --- app_catalog ---
    op.create_table(
        "app_catalog",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("sp_object_id", sa.String(length=64), nullable=False),
        sa.Column("app_id", sa.String(length=64), nullable=True),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("sso_mode", sa.String(length=64), nullable=True),
        sa.Column("sso_type", sa.String(length=32), nullable=True),
        sa.Column("app_source", sa.String(length=16), nullable=True),
        sa.Column("account_enabled", sa.Boolean(), nullable=True),
        sa.Column("owners_json", JSONB, nullable=True),
        sa.Column("synced_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_app_catalog_sp_object_id", "app_catalog", ["sp_object_id"], unique=True)
    op.create_index("ix_app_catalog_display_name", "app_catalog", ["display_name"])
    op.create_index("ix_app_catalog_app_source", "app_catalog", ["app_source"])
    op.create_index("ix_app_catalog_synced_at", "app_catalog", ["synced_at"])

    # --- review_schedules ---
    op.create_table(
        "review_schedules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("owner_email", sa.String(length=255), nullable=False),
        sa.Column("owner_name", sa.String(length=255), nullable=False),
        sa.Column("cadence", sa.String(length=32), nullable=False),
        sa.Column("start_date", sa.DateTime(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_by_email", sa.String(length=255), nullable=False),
        sa.Column("created_by_name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_review_schedules_cadence", "review_schedules", ["cadence"])
    op.create_index("ix_review_schedules_next_run_at", "review_schedules", ["next_run_at"])
    op.create_index("ix_review_schedules_status", "review_schedules", ["status"])

    # --- review_schedule_apps ---
    op.create_table(
        "review_schedule_apps",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("schedule_id", UUID(as_uuid=True), sa.ForeignKey("review_schedules.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sp_object_id", sa.String(length=64), nullable=False),
        sa.Column("app_id", sa.String(length=64), nullable=True),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("schedule_id", "sp_object_id", name="uq_review_schedule_app"),
    )
    op.create_index("ix_review_schedule_apps_schedule_id", "review_schedule_apps", ["schedule_id"])
    op.create_index("ix_review_schedule_apps_sp_object_id", "review_schedule_apps", ["sp_object_id"])

    # --- review_schedule_runs ---
    op.create_table(
        "review_schedule_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("schedule_id", UUID(as_uuid=True), sa.ForeignKey("review_schedules.id", ondelete="CASCADE"), nullable=False),
        sa.Column("campaign_id", UUID(as_uuid=True), sa.ForeignKey("app_review_campaigns.id", ondelete="SET NULL"), nullable=True),
        sa.Column("trigger_type", sa.String(length=16), nullable=False),
        sa.Column("triggered_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("safe_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("flag_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manual_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_review_schedule_runs_schedule_id", "review_schedule_runs", ["schedule_id"])
    op.create_index("ix_review_schedule_runs_campaign_id", "review_schedule_runs", ["campaign_id"])
    op.create_index("ix_review_schedule_runs_triggered_at", "review_schedule_runs", ["triggered_at"])
    op.create_index("ix_review_schedule_runs_status", "review_schedule_runs", ["status"])

    # --- security_rules (+ seed) ---
    security_rules = op.create_table(
        "security_rules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("threshold", sa.Integer(), nullable=True),
        sa.Column("updated_by_email", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_security_rules_key", "security_rules", ["key"], unique=True)

    now = datetime.utcnow()
    op.bulk_insert(
        security_rules,
        [
            {
                "id": uuid4(),
                "key": r["key"],
                "label": r["label"],
                "description": r["description"],
                "enabled": r["enabled"],
                "severity": r["severity"],
                "outcome": r["outcome"],
                "threshold": r["threshold"],
                "updated_by_email": None,
                "created_at": now,
                "updated_at": now,
            }
            for r in SEED_RULES
        ],
    )


def downgrade() -> None:
    op.drop_table("security_rules")
    op.drop_table("review_schedule_runs")
    op.drop_table("review_schedule_apps")
    op.drop_table("review_schedules")
    op.drop_table("app_catalog")
    op.drop_index("ix_app_review_apps_classification", table_name="app_review_apps")
    op.drop_column("app_review_apps", "classification_reasons")
    op.drop_column("app_review_apps", "classification")
