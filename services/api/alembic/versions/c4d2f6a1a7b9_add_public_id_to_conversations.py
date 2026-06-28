"""add public id to conversations

Revision ID: c4d2f6a1a7b9
Revises: b5d6c4b13e2a
Create Date: 2026-06-05 15:10:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4d2f6a1a7b9"
down_revision: Union[str, None] = "b5d6c4b13e2a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SEQUENCE_NAME = "conversations_public_id_seq"


def upgrade() -> None:
    op.add_column("conversations", sa.Column("public_id", sa.Integer(), nullable=True))
    op.execute(sa.text(f"CREATE SEQUENCE IF NOT EXISTS {SEQUENCE_NAME}"))
    op.execute(sa.text(f"ALTER SEQUENCE {SEQUENCE_NAME} OWNED BY conversations.public_id"))
    op.execute(sa.text(f"ALTER TABLE conversations ALTER COLUMN public_id SET DEFAULT nextval('{SEQUENCE_NAME}')"))
    op.execute(sa.text(f"UPDATE conversations SET public_id = nextval('{SEQUENCE_NAME}') WHERE public_id IS NULL"))
    op.execute(
        sa.text(
            f"SELECT setval('{SEQUENCE_NAME}', COALESCE((SELECT MAX(public_id) FROM conversations), 1), true)"
        )
    )
    op.alter_column("conversations", "public_id", nullable=False)
    op.create_index(op.f("ix_conversations_public_id"), "conversations", ["public_id"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_conversations_public_id"), table_name="conversations")
    op.execute(sa.text("ALTER TABLE conversations ALTER COLUMN public_id DROP DEFAULT"))
    op.drop_column("conversations", "public_id")
    op.execute(sa.text(f"DROP SEQUENCE IF EXISTS {SEQUENCE_NAME}"))
