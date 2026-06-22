"""add soc triage tables

Revision ID: f6b4c2d9a710
Revises: e4f6a8b2c901
Create Date: 2026-06-16 13:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "f6b4c2d9a710"
down_revision: Union[str, None] = "e4f6a8b2c901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "soc_alerts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=255), nullable=False),
        sa.Column("source_system", sa.String(length=50), server_default="sentinel", nullable=False),
        sa.Column("source_alert_id", sa.String(length=255), nullable=False),
        sa.Column("sentinel_incident_id", sa.String(length=255), nullable=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("severity", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=100), nullable=True),
        sa.Column("rule_name", sa.String(length=255), nullable=True),
        sa.Column("rule_id", sa.String(length=255), nullable=True),
        sa.Column("mitre_tactics", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("entities_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("raw_payload", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("normalized_summary", sa.Text(), nullable=False),
        sa.Column("embedding", sa.Text(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ingested_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "source_system", "source_alert_id", name="uq_soc_alert_source"),
    )
    op.execute("ALTER TABLE soc_alerts ALTER COLUMN embedding TYPE vector(1536) USING embedding::vector(1536)")
    for column in ["tenant_id", "source_alert_id", "sentinel_incident_id", "title", "severity", "rule_name", "rule_id", "ingested_at"]:
        op.create_index(f"ix_soc_alerts_{column}", "soc_alerts", [column])
    op.execute("CREATE INDEX ix_soc_alerts_embedding ON soc_alerts USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)")

    op.create_table(
        "soc_alert_entities",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=255), nullable=False),
        sa.Column("alert_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("entity_type", sa.String(length=100), nullable=False),
        sa.Column("entity_value", sa.String(length=500), nullable=False),
        sa.Column("display_name", sa.String(length=500), nullable=True),
        sa.Column("reputation_score", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["alert_id"], ["soc_alerts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ["tenant_id", "alert_id", "entity_type", "entity_value"]:
        op.create_index(f"ix_soc_alert_entities_{column}", "soc_alert_entities", [column])

    op.create_table(
        "soc_triage_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=255), nullable=False),
        sa.Column("alert_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analyst_email", sa.String(length=255), nullable=False),
        sa.Column("recommendation", sa.String(length=100), nullable=False),
        sa.Column("confidence", sa.String(length=50), nullable=False),
        sa.Column("openclaw_explanation", sa.Text(), nullable=False),
        sa.Column("safety_gates", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("iam_context", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("evidence_snapshot", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["alert_id"], ["soc_alerts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ["tenant_id", "alert_id", "analyst_email", "created_at"]:
        op.create_index(f"ix_soc_triage_runs_{column}", "soc_triage_runs", [column])

    op.create_table(
        "soc_similarity_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=255), nullable=False),
        sa.Column("triage_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("alert_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("similar_alert_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("similarity_score", sa.Float(), nullable=False),
        sa.Column("structured_match_score", sa.Float(), server_default="0", nullable=False),
        sa.Column("prior_decision", sa.String(length=100), nullable=True),
        sa.Column("prior_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["alert_id"], ["soc_alerts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["similar_alert_id"], ["soc_alerts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["triage_run_id"], ["soc_triage_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ["tenant_id", "triage_run_id", "alert_id", "similar_alert_id"]:
        op.create_index(f"ix_soc_similarity_evidence_{column}", "soc_similarity_evidence", [column])

    op.create_table(
        "soc_analyst_decisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=255), nullable=False),
        sa.Column("alert_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("triage_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("analyst_email", sa.String(length=255), nullable=False),
        sa.Column("decision", sa.String(length=100), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("recommendation_snapshot", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("evidence_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["alert_id"], ["soc_alerts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["triage_run_id"], ["soc_triage_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ["tenant_id", "alert_id", "analyst_email", "decision", "created_at"]:
        op.create_index(f"ix_soc_analyst_decisions_{column}", "soc_analyst_decisions", [column])

    op.create_table(
        "soc_rule_stats",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=255), nullable=False),
        sa.Column("rule_name", sa.String(length=255), nullable=False),
        sa.Column("total_seen", sa.Integer(), server_default="0", nullable=False),
        sa.Column("false_positive_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("true_positive_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "rule_name", name="uq_soc_rule_stats"),
    )
    op.create_index("ix_soc_rule_stats_tenant_id", "soc_rule_stats", ["tenant_id"])
    op.create_index("ix_soc_rule_stats_rule_name", "soc_rule_stats", ["rule_name"])

    op.create_table(
        "soc_entity_reputation",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=255), nullable=False),
        sa.Column("entity_type", sa.String(length=100), nullable=False),
        sa.Column("entity_value", sa.String(length=500), nullable=False),
        sa.Column("seen_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("false_positive_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("true_positive_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_privileged", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "entity_type", "entity_value", name="uq_soc_entity_reputation"),
    )
    for column in ["tenant_id", "entity_type", "entity_value"]:
        op.create_index(f"ix_soc_entity_reputation_{column}", "soc_entity_reputation", [column])


def downgrade() -> None:
    op.drop_table("soc_entity_reputation")
    op.drop_table("soc_rule_stats")
    op.drop_table("soc_analyst_decisions")
    op.drop_table("soc_similarity_evidence")
    op.drop_table("soc_triage_runs")
    op.drop_table("soc_alert_entities")
    op.drop_index("ix_soc_alerts_embedding", table_name="soc_alerts")
    op.drop_table("soc_alerts")
