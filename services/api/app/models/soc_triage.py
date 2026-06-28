from __future__ import annotations

from datetime import datetime
from uuid import UUID as PyUUID, uuid4

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from app.database import Base


class Vector1536(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **_: object) -> str:
        return "vector(1536)"

    def bind_processor(self, dialect):
        def process(value):
            if value is None:
                return None
            if isinstance(value, str):
                return value
            return "[" + ",".join(str(float(item)) for item in value) + "]"

        return process


class SocAlert(Base):
    __tablename__ = "soc_alerts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "source_system", "source_alert_id", name="uq_soc_alert_source"),
    )

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[str] = mapped_column(String(255), index=True)
    source_system: Mapped[str] = mapped_column(String(50), default="sentinel")
    source_alert_id: Mapped[str] = mapped_column(String(255), index=True)
    sentinel_incident_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(500), index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[str] = mapped_column(String(50), index=True)
    status: Mapped[str | None] = mapped_column(String(100), nullable=True)
    rule_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    rule_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    mitre_tactics: Mapped[list[str]] = mapped_column(JSON, default=list)
    entities_json: Mapped[list[dict]] = mapped_column(JSON, default=list)
    raw_payload: Mapped[dict] = mapped_column(JSON, default=dict)
    normalized_summary: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector1536(), nullable=True)
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SocAlertEntity(Base):
    __tablename__ = "soc_alert_entities"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[str] = mapped_column(String(255), index=True)
    alert_id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("soc_alerts.id", ondelete="CASCADE"), index=True)
    entity_type: Mapped[str] = mapped_column(String(100), index=True)
    entity_value: Mapped[str] = mapped_column(String(500), index=True)
    display_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reputation_score: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SocTriageRun(Base):
    __tablename__ = "soc_triage_runs"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[str] = mapped_column(String(255), index=True)
    alert_id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("soc_alerts.id", ondelete="CASCADE"), index=True)
    analyst_email: Mapped[str] = mapped_column(String(255), index=True)
    recommendation: Mapped[str] = mapped_column(String(100))
    confidence: Mapped[str] = mapped_column(String(50))
    openclaw_explanation: Mapped[str] = mapped_column(Text)
    safety_gates: Mapped[list[dict]] = mapped_column(JSON, default=list)
    iam_context: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class SocSimilarityEvidence(Base):
    __tablename__ = "soc_similarity_evidence"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[str] = mapped_column(String(255), index=True)
    triage_run_id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("soc_triage_runs.id", ondelete="CASCADE"), index=True)
    alert_id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("soc_alerts.id", ondelete="CASCADE"), index=True)
    similar_alert_id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("soc_alerts.id", ondelete="CASCADE"), index=True)
    similarity_score: Mapped[float] = mapped_column(Float)
    structured_match_score: Mapped[float] = mapped_column(Float, default=0)
    prior_decision: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prior_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SocAnalystDecision(Base):
    __tablename__ = "soc_analyst_decisions"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[str] = mapped_column(String(255), index=True)
    alert_id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("soc_alerts.id", ondelete="CASCADE"), index=True)
    triage_run_id: Mapped[PyUUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("soc_triage_runs.id"), nullable=True)
    analyst_email: Mapped[str] = mapped_column(String(255), index=True)
    decision: Mapped[str] = mapped_column(String(100), index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class SocRuleStat(Base):
    __tablename__ = "soc_rule_stats"
    __table_args__ = (UniqueConstraint("tenant_id", "rule_name", name="uq_soc_rule_stats"),)

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[str] = mapped_column(String(255), index=True)
    rule_name: Mapped[str] = mapped_column(String(255), index=True)
    total_seen: Mapped[int] = mapped_column(Integer, default=0)
    false_positive_count: Mapped[int] = mapped_column(Integer, default=0)
    true_positive_count: Mapped[int] = mapped_column(Integer, default=0)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SocEntityReputation(Base):
    __tablename__ = "soc_entity_reputation"
    __table_args__ = (UniqueConstraint("tenant_id", "entity_type", "entity_value", name="uq_soc_entity_reputation"),)

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[str] = mapped_column(String(255), index=True)
    entity_type: Mapped[str] = mapped_column(String(100), index=True)
    entity_value: Mapped[str] = mapped_column(String(500), index=True)
    seen_count: Mapped[int] = mapped_column(Integer, default=0)
    false_positive_count: Mapped[int] = mapped_column(Integer, default=0)
    true_positive_count: Mapped[int] = mapped_column(Integer, default=0)
    is_privileged: Mapped[bool] = mapped_column(Boolean, default=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
