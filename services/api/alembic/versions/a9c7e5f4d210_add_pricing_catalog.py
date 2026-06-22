"""add pricing catalog

Revision ID: a9c7e5f4d210
Revises: f6b4c2d9a710
Create Date: 2026-06-19 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "a9c7e5f4d210"
down_revision: Union[str, None] = "f6b4c2d9a710"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pricing_catalog",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_type", sa.String(length=50), nullable=False),
        sa.Column("source_id", sa.String(length=255), nullable=True),
        sa.Column("source_name", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("monthly_cost", sa.Numeric(12, 2), nullable=True),
        sa.Column("currency", sa.String(length=10), nullable=False, server_default="USD"),
        sa.Column("pricing_source", sa.String(length=50), nullable=False, server_default="unknown"),
        sa.Column("confidence", sa.String(length=50), nullable=False, server_default="low"),
        sa.Column("effective_from", sa.DateTime(), nullable=True),
        sa.Column("effective_to", sa.DateTime(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pricing_catalog_source_type", "pricing_catalog", ["source_type"])
    op.create_index("ix_pricing_catalog_source_id", "pricing_catalog", ["source_id"])
    op.create_index("ix_pricing_catalog_source_name", "pricing_catalog", ["source_name"])
    op.create_index("ix_pricing_catalog_is_active", "pricing_catalog", ["is_active"])
    op.create_unique_constraint(
        "uq_pricing_catalog_source_type_source_id",
        "pricing_catalog",
        ["source_type", "source_id"],
    )
    op.create_unique_constraint(
        "uq_pricing_catalog_source_type_source_name",
        "pricing_catalog",
        ["source_type", "source_name"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_pricing_catalog_source_type_source_name", "pricing_catalog", type_="unique")
    op.drop_constraint("uq_pricing_catalog_source_type_source_id", "pricing_catalog", type_="unique")
    op.drop_index("ix_pricing_catalog_is_active", table_name="pricing_catalog")
    op.drop_index("ix_pricing_catalog_source_name", table_name="pricing_catalog")
    op.drop_index("ix_pricing_catalog_source_id", table_name="pricing_catalog")
    op.drop_index("ix_pricing_catalog_source_type", table_name="pricing_catalog")
    op.drop_table("pricing_catalog")
