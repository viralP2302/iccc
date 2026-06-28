"""add resource level cost tables

Revision ID: d3f8a6c4b912
Revises: c2f4e8a9b731
Create Date: 2026-06-26 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d3f8a6c4b912"
down_revision: Union[str, None] = "c2f4e8a9b731"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "resource_groups",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("subscription_id", sa.String(), nullable=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("location", sa.String(), nullable=True),
        sa.Column("cost_mtd", sa.Numeric(18, 4), nullable=True),
        sa.Column("refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["subscription_id"], ["subscription_registry.subscription_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_resource_groups_subscription_id", "resource_groups", ["subscription_id"])
    op.create_index("ix_resource_groups_refreshed_at", "resource_groups", ["refreshed_at"])

    op.create_table(
        "azure_resources",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("resource_group_id", sa.String(), nullable=True),
        sa.Column("subscription_id", sa.String(), nullable=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("resource_type", sa.String(), nullable=True),
        sa.Column("sku", sa.String(), nullable=True),
        sa.Column("location", sa.String(), nullable=True),
        sa.Column("tags", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("cost_mtd", sa.Numeric(18, 4), nullable=True),
        sa.Column("cost_forecast", sa.Numeric(18, 4), nullable=True),
        sa.Column("cpu_avg_30d", sa.Numeric(5, 2), nullable=True),
        sa.Column("memory_avg_30d", sa.Numeric(5, 2), nullable=True),
        sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("days_idle", sa.Integer(), nullable=True),
        sa.Column("power_state", sa.String(), nullable=True),
        sa.Column("waste_signal", sa.String(), nullable=True),
        sa.Column("waste_severity", sa.String(), nullable=True),
        sa.Column("monthly_saving", sa.Numeric(18, 4), nullable=True),
        sa.Column("refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["resource_group_id"], ["resource_groups.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_azure_resources_resource_group_id", "azure_resources", ["resource_group_id"])
    op.create_index("ix_azure_resources_subscription_id", "azure_resources", ["subscription_id"])
    op.create_index("ix_azure_resources_resource_type", "azure_resources", ["resource_type"])
    op.create_index("ix_azure_resources_waste_signal", "azure_resources", ["waste_signal"])
    op.create_index("ix_azure_resources_waste_severity", "azure_resources", ["waste_severity"])
    op.create_index("ix_azure_resources_refreshed_at", "azure_resources", ["refreshed_at"])

    op.create_table(
        "resource_attribution",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("resource_id", sa.String(), nullable=True),
        sa.Column("user_upn", sa.String(), nullable=True),
        sa.Column("user_name", sa.String(), nullable=True),
        sa.Column("attribution_type", sa.String(), nullable=True),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("last_action_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_action", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["resource_id"], ["azure_resources.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_resource_attribution_resource_id", "resource_attribution", ["resource_id"])
    op.create_index("ix_resource_attribution_user_upn", "resource_attribution", ["user_upn"])

    op.create_table(
        "resource_insights",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("resource_id", sa.String(), nullable=True),
        sa.Column("insight_text", sa.Text(), nullable=True),
        sa.Column("action", sa.String(), nullable=True),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["resource_id"], ["azure_resources.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_resource_insights_resource_id", "resource_insights", ["resource_id"])


def downgrade() -> None:
    op.drop_index("ix_resource_insights_resource_id", table_name="resource_insights")
    op.drop_table("resource_insights")
    op.drop_index("ix_resource_attribution_user_upn", table_name="resource_attribution")
    op.drop_index("ix_resource_attribution_resource_id", table_name="resource_attribution")
    op.drop_table("resource_attribution")
    op.drop_index("ix_azure_resources_refreshed_at", table_name="azure_resources")
    op.drop_index("ix_azure_resources_waste_severity", table_name="azure_resources")
    op.drop_index("ix_azure_resources_waste_signal", table_name="azure_resources")
    op.drop_index("ix_azure_resources_resource_type", table_name="azure_resources")
    op.drop_index("ix_azure_resources_subscription_id", table_name="azure_resources")
    op.drop_index("ix_azure_resources_resource_group_id", table_name="azure_resources")
    op.drop_table("azure_resources")
    op.drop_index("ix_resource_groups_refreshed_at", table_name="resource_groups")
    op.drop_index("ix_resource_groups_subscription_id", table_name="resource_groups")
    op.drop_table("resource_groups")
