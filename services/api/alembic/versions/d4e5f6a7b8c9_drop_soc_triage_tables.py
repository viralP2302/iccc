"""drop soc triage tables (SOC feature removed)

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-07-02 17:40:00.000000

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Dropped in FK-safe order (children first). CASCADE guards against any
# lingering constraints; IF EXISTS keeps it idempotent for fresh databases.
_TABLES = [
    "soc_similarity_evidence",
    "soc_analyst_decisions",
    "soc_alert_entities",
    "soc_triage_runs",
    "soc_entity_reputation",
    "soc_rule_stats",
    "soc_alerts",
]


def upgrade() -> None:
    for table in _TABLES:
        op.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE')


def downgrade() -> None:
    # SOC triage has been removed from the product; re-creating the tables is
    # intentionally not supported. Restore from the create migration if needed.
    raise NotImplementedError("SOC triage tables cannot be recreated after removal.")
