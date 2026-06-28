"""add forecast to subscription registry

Revision ID: e4b9c2d1f038
Revises: d3f8a6c4b912
Create Date: 2026-06-26 00:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4b9c2d1f038"
down_revision: Union[str, None] = "d3f8a6c4b912"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("subscription_registry", sa.Column("cost_forecast_eom", sa.Numeric(18, 4), nullable=True))
    op.add_column("subscription_registry", sa.Column("forecast_method", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("subscription_registry", "forecast_method")
    op.drop_column("subscription_registry", "cost_forecast_eom")
