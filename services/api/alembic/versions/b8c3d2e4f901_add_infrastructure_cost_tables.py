"""add infrastructure cost tables

Revision ID: b8c3d2e4f901
Revises: a9c7e5f4d210
Create Date: 2026-06-25 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b8c3d2e4f901"
down_revision: Union[str, None] = "a9c7e5f4d210"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "subscription_registry",
        sa.Column("subscription_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("state", sa.String(length=50), nullable=False),
        sa.Column("product_group", sa.String(length=100), nullable=False),
        sa.Column("environment", sa.String(length=100), nullable=False),
        sa.Column("is_tagged", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.PrimaryKeyConstraint("subscription_id"),
    )
    op.create_index("ix_subscription_registry_name", "subscription_registry", ["name"])
    op.create_index("ix_subscription_registry_state", "subscription_registry", ["state"])
    op.create_index("ix_subscription_registry_product_group", "subscription_registry", ["product_group"])
    op.create_index("ix_subscription_registry_environment", "subscription_registry", ["environment"])
    op.create_index("ix_subscription_registry_is_tagged", "subscription_registry", ["is_tagged"])
    op.create_index("ix_subscription_registry_last_seen_at", "subscription_registry", ["last_seen_at"])
    op.create_index("ix_subscription_registry_is_active", "subscription_registry", ["is_active"])

    op.create_table(
        "subscription_cost_history",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("subscription_id", sa.String(length=64), nullable=False),
        sa.Column("cost_usd", sa.Numeric(14, 4), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="USD"),
        sa.Column("billing_period", sa.Date(), nullable=False),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["subscription_id"], ["subscription_registry.subscription_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("subscription_id", "snapshot_date", name="uq_subscription_cost_history_subscription_snapshot"),
    )
    op.create_index("ix_subscription_cost_history_subscription_id", "subscription_cost_history", ["subscription_id"])
    op.create_index("ix_subscription_cost_history_billing_period", "subscription_cost_history", ["billing_period"])
    op.create_index("ix_subscription_cost_history_snapshot_date", "subscription_cost_history", ["snapshot_date"])
    op.create_index("ix_subscription_cost_history_fetched_at", "subscription_cost_history", ["fetched_at"])

    op.create_table(
        "subscription_tags",
        sa.Column("subscription_id", sa.String(length=64), nullable=False),
        sa.Column("product_group", sa.String(length=100), nullable=False),
        sa.Column("environment", sa.String(length=100), nullable=False),
        sa.Column("owner_email", sa.String(length=255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("tagged_by", sa.String(length=255), nullable=True),
        sa.Column("tagged_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["subscription_id"], ["subscription_registry.subscription_id"]),
        sa.PrimaryKeyConstraint("subscription_id"),
    )

    op.create_table(
        "cost_sync_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("subscriptions_fetched", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("new_subscriptions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="running"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("triggered_by", sa.String(length=50), nullable=False, server_default="scheduler"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_cost_sync_log_started_at", "cost_sync_log", ["started_at"])
    op.create_index("ix_cost_sync_log_status", "cost_sync_log", ["status"])
    op.create_index("ix_cost_sync_log_triggered_by", "cost_sync_log", ["triggered_by"])

    op.create_table(
        "license_snapshot",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sku_id", sa.String(length=255), nullable=False),
        sa.Column("sku_name", sa.String(length=255), nullable=False),
        sa.Column("total_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consumed_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unused_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sku_id", "snapshot_date", name="uq_license_snapshot_sku_snapshot"),
    )
    op.create_index("ix_license_snapshot_sku_id", "license_snapshot", ["sku_id"])
    op.create_index("ix_license_snapshot_snapshot_date", "license_snapshot", ["snapshot_date"])


def downgrade() -> None:
    op.drop_index("ix_license_snapshot_snapshot_date", table_name="license_snapshot")
    op.drop_index("ix_license_snapshot_sku_id", table_name="license_snapshot")
    op.drop_table("license_snapshot")
    op.drop_index("ix_cost_sync_log_triggered_by", table_name="cost_sync_log")
    op.drop_index("ix_cost_sync_log_status", table_name="cost_sync_log")
    op.drop_index("ix_cost_sync_log_started_at", table_name="cost_sync_log")
    op.drop_table("cost_sync_log")
    op.drop_table("subscription_tags")
    op.drop_index("ix_subscription_cost_history_fetched_at", table_name="subscription_cost_history")
    op.drop_index("ix_subscription_cost_history_snapshot_date", table_name="subscription_cost_history")
    op.drop_index("ix_subscription_cost_history_billing_period", table_name="subscription_cost_history")
    op.drop_index("ix_subscription_cost_history_subscription_id", table_name="subscription_cost_history")
    op.drop_table("subscription_cost_history")
    op.drop_index("ix_subscription_registry_is_active", table_name="subscription_registry")
    op.drop_index("ix_subscription_registry_last_seen_at", table_name="subscription_registry")
    op.drop_index("ix_subscription_registry_is_tagged", table_name="subscription_registry")
    op.drop_index("ix_subscription_registry_environment", table_name="subscription_registry")
    op.drop_index("ix_subscription_registry_product_group", table_name="subscription_registry")
    op.drop_index("ix_subscription_registry_state", table_name="subscription_registry")
    op.drop_index("ix_subscription_registry_name", table_name="subscription_registry")
    op.drop_table("subscription_registry")
