from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


SocDecision = Literal["false_positive", "benign_positive", "true_positive", "escalate"]


class SocAlertEntityResponse(BaseModel):
    id: UUID | None = None
    entity_type: str
    entity_value: str
    display_name: str | None = None
    reputation_score: int = 0


class SocDecisionResponse(BaseModel):
    id: UUID
    decision: str
    notes: str | None = None
    analyst_email: str
    created_at: datetime


class SocAlertListItem(BaseModel):
    id: UUID
    source_alert_id: str
    title: str
    severity: str
    status: str | None = None
    rule_name: str | None = None
    last_seen_at: datetime | None = None
    entity_count: int = 0
    latest_decision: str | None = None


class SocAlertDetail(SocAlertListItem):
    tenant_id: str
    description: str | None = None
    sentinel_incident_id: str | None = None
    rule_id: str | None = None
    mitre_tactics: list[str] = Field(default_factory=list)
    normalized_summary: str
    entities: list[SocAlertEntityResponse] = Field(default_factory=list)
    latest_triage: dict | None = None
    decisions: list[SocDecisionResponse] = Field(default_factory=list)


class SocAlertsResponse(BaseModel):
    alerts: list[SocAlertListItem]
    total: int
    sample_mode: bool = False


class SocSyncRequest(BaseModel):
    lookback_hours: int | None = Field(default=None, ge=1, le=720)
    limit: int = Field(default=50, ge=1, le=200)


class SocSyncResponse(BaseModel):
    ok: bool
    imported: int
    updated: int
    skipped: int
    message: str


class SocSafetyGate(BaseModel):
    key: str
    label: str
    triggered: bool
    detail: str


class SocSimilarAlert(BaseModel):
    alert_id: UUID
    title: str
    severity: str
    rule_name: str | None = None
    similarity_score: float
    structured_match_score: float
    prior_decision: str | None = None
    prior_notes: str | None = None
    last_seen_at: datetime | None = None


class SocAnalyzeResponse(BaseModel):
    triage_run_id: UUID
    recommendation: str
    confidence: str
    openclaw_explanation: str
    safety_gates: list[SocSafetyGate]
    similar_alerts: list[SocSimilarAlert]
    iam_context: dict


class SocDecisionRequest(BaseModel):
    decision: SocDecision
    notes: str | None = None
    triage_run_id: UUID | None = None


class SocStatsResponse(BaseModel):
    total_alerts: int
    high_severity_open: int
    decisions_recorded: int
    false_positive_rate: float
    rules_seen: int
