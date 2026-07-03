"""add tenant_key for multi-tenant cost (subscription_registry + azure_resources)

Revision ID: d1f3b5a7c920
Revises: c5e7a9b1d342
Create Date: 2026-06-30 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d1f3b5a7c920"
down_revision: Union[str, None] = "c5e7a9b1d342"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # server_default tags every existing row (and any insert that predates the
    # tenant-aware sync) as the primary "inception" tenant, so this is safe to
    # apply without a data backfill.
    op.add_column(
        "subscription_registry",
        sa.Column("tenant_key", sa.String(64), nullable=False, server_default="inception"),
    )
    op.create_index("ix_subscription_registry_tenant_key", "subscription_registry", ["tenant_key"])

    op.add_column(
        "azure_resources",
        sa.Column("tenant_key", sa.String(64), nullable=False, server_default="inception"),
    )
    op.create_index("ix_azure_resources_tenant_key", "azure_resources", ["tenant_key"])


def downgrade() -> None:
    op.drop_index("ix_azure_resources_tenant_key", table_name="azure_resources")
    op.drop_column("azure_resources", "tenant_key")
    op.drop_index("ix_subscription_registry_tenant_key", table_name="subscription_registry")
    op.drop_column("subscription_registry", "tenant_key")
