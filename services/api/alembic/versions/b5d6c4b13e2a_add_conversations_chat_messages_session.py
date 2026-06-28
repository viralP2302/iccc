"""add conversations chat messages session

Revision ID: b5d6c4b13e2a
Revises: 7278c88c563e
Create Date: 2026-06-04 17:05:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "b5d6c4b13e2a"
down_revision: Union[str, None] = "7278c88c563e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("openclaw_session_id", sa.String(length=255), nullable=True),
        sa.Column("user_email", sa.String(length=255), nullable=True),
        sa.Column("intent", sa.String(length=255), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_conversations_openclaw_session_id"), "conversations", ["openclaw_session_id"], unique=False)
    op.create_index(op.f("ix_conversations_user_email"), "conversations", ["user_email"], unique=False)

    op.create_table(
        "chat_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("role", sa.String(length=50), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("case_number", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_chat_messages_conversation_id"), "chat_messages", ["conversation_id"], unique=False)

    op.add_column("access_requests", sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_access_requests_conversation_id_conversations",
        "access_requests",
        "conversations",
        ["conversation_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint("fk_access_requests_conversation_id_conversations", "access_requests", type_="foreignkey")
    op.drop_column("access_requests", "conversation_id")
    op.drop_index(op.f("ix_chat_messages_conversation_id"), table_name="chat_messages")
    op.drop_table("chat_messages")
    op.drop_index(op.f("ix_conversations_user_email"), table_name="conversations")
    op.drop_index(op.f("ix_conversations_openclaw_session_id"), table_name="conversations")
    op.drop_table("conversations")
