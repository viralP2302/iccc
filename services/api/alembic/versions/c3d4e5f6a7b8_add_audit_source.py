"""add source column to audit_log

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-07-02 17:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "audit_log",
        sa.Column("source", sa.String(length=50), nullable=False, server_default="system"),
    )
    op.create_index("ix_audit_log_source", "audit_log", ["source"])


def downgrade() -> None:
    op.drop_index("ix_audit_log_source", table_name="audit_log")
    op.drop_column("audit_log", "source")
