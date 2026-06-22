"""add workflow drafts and request metadata

Revision ID: f2b1a5c9d001
Revises: c4d2f6a1a7b9
Create Date: 2026-06-05 22:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "f2b1a5c9d001"
down_revision: Union[str, None] = "c4d2f6a1a7b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("access_requests", sa.Column("workflow_type", sa.String(length=50), nullable=True))
    op.add_column("access_requests", sa.Column("workflow_payload_json", sa.JSON(), nullable=True))
    op.create_index(op.f("ix_access_requests_workflow_type"), "access_requests", ["workflow_type"], unique=False)

    op.create_table(
        "workflow_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workflow_type", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("current_step", sa.Integer(), nullable=False),
        sa.Column("user_email", sa.String(length=255), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("openclaw_session_id", sa.String(length=255), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("uploaded_document_name", sa.String(length=255), nullable=True),
        sa.Column("uploaded_document_text", sa.Text(), nullable=True),
        sa.Column("extracted_fields_json", sa.JSON(), nullable=True),
        sa.Column("submitted_case_number", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_workflow_drafts_workflow_type"), "workflow_drafts", ["workflow_type"], unique=False)
    op.create_index(op.f("ix_workflow_drafts_status"), "workflow_drafts", ["status"], unique=False)
    op.create_index(op.f("ix_workflow_drafts_user_email"), "workflow_drafts", ["user_email"], unique=False)
    op.create_index(op.f("ix_workflow_drafts_conversation_id"), "workflow_drafts", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_workflow_drafts_submitted_case_number"), "workflow_drafts", ["submitted_case_number"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_workflow_drafts_submitted_case_number"), table_name="workflow_drafts")
    op.drop_index(op.f("ix_workflow_drafts_conversation_id"), table_name="workflow_drafts")
    op.drop_index(op.f("ix_workflow_drafts_user_email"), table_name="workflow_drafts")
    op.drop_index(op.f("ix_workflow_drafts_status"), table_name="workflow_drafts")
    op.drop_index(op.f("ix_workflow_drafts_workflow_type"), table_name="workflow_drafts")
    op.drop_table("workflow_drafts")

    op.drop_index(op.f("ix_access_requests_workflow_type"), table_name="access_requests")
    op.drop_column("access_requests", "workflow_payload_json")
    op.drop_column("access_requests", "workflow_type")
