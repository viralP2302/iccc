from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import SocAlert, SocAlertEntity, SocAnalystDecision, SocTriageRun
from app.schemas.soc_triage import (
    SocAlertDetail,
    SocAlertEntityResponse,
    SocAlertListItem,
    SocAlertsResponse,
    SocAnalyzeResponse,
    SocDecisionRequest,
    SocDecisionResponse,
    SocStatsResponse,
    SocSyncRequest,
    SocSyncResponse,
)
from app.services import soc_triage_service as service
from app.services.soc_triage_service import SocActor

router = APIRouter(prefix="/soc-triage", tags=["soc-triage"])


def current_soc_actor(
    x_user_email: str | None = Header(default=None, alias="X-User-Email"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> SocActor:
    # Temporary until Entra SSO session is enforced.
    email = (x_user_email or settings.default_operator_email or "").strip()
    if not email:
        raise HTTPException(status_code=400, detail="Operator email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
    tenant_id = (x_tenant_id or settings.default_tenant_id).strip()
    return SocActor(email=email, role=(x_user_role or "security_analyst").strip(), tenant_id=tenant_id)


def _latest_decision(db: Session, actor: SocActor, alert_id: UUID) -> SocAnalystDecision | None:
    return (
        db.query(SocAnalystDecision)
        .filter(SocAnalystDecision.tenant_id == actor.tenant_id, SocAnalystDecision.alert_id == alert_id)
        .order_by(SocAnalystDecision.created_at.desc())
        .first()
    )


def _alert_list_item(db: Session, actor: SocActor, wrapped: dict) -> SocAlertListItem:
    alert = wrapped["alert"]
    return SocAlertListItem(
        id=alert.id,
        source_alert_id=alert.source_alert_id,
        title=alert.title,
        severity=alert.severity,
        status=alert.status,
        rule_name=alert.rule_name,
        last_seen_at=alert.last_seen_at,
        entity_count=wrapped.get("entity_count", 0),
        latest_decision=wrapped.get("latest_decision"),
    )


@router.post("/sync", response_model=SocSyncResponse)
async def sync_sentinel(
    body: SocSyncRequest,
    x_sentinel_token: str | None = Header(default=None, alias="X-Sentinel-Token"),
    db: Session = Depends(get_db),
    actor: SocActor = Depends(current_soc_actor),
):
    result = await service.sync_sentinel(
        db,
        actor,
        token=x_sentinel_token,
        lookback_hours=body.lookback_hours or service.settings.soc_sentinel_default_lookback_hours,
        limit=body.limit,
    )
    return SocSyncResponse.model_validate(result)


@router.post("/sample", response_model=SocSyncResponse)
async def seed_sample(
    db: Session = Depends(get_db),
    actor: SocActor = Depends(current_soc_actor),
):
    if not settings.demo_mode:
        raise HTTPException(status_code=403, detail="Sample SOC alerts are only available when DEMO_MODE=true.")
    imported = await service.seed_sample_alerts(db, actor)
    return SocSyncResponse(ok=True, imported=imported, updated=0, skipped=0, message="Sample SOC triage alerts are ready.")


@router.get("/alerts", response_model=SocAlertsResponse)
def list_alerts(
    severity: str | None = Query(default=None),
    rule: str | None = Query(default=None),
    entity: str | None = Query(default=None),
    decision: str | None = Query(default=None),
    db: Session = Depends(get_db),
    actor: SocActor = Depends(current_soc_actor),
):
    rows, total = service.list_alerts(db, actor, severity, rule, entity, decision)
    has_sample_alerts = (
        db.query(SocAlert.id)
        .filter(SocAlert.tenant_id == actor.tenant_id, SocAlert.source_alert_id.like("sample-%"))
        .first()
        is not None
    )
    sentinel_configured = bool(service.settings.soc_sentinel_workspace_id and service.settings.soc_sentinel_access_token)
    return SocAlertsResponse(
        alerts=[_alert_list_item(db, actor, row) for row in rows],
        total=total,
        sample_mode=has_sample_alerts and not sentinel_configured,
    )


@router.get("/alerts/{alert_id}", response_model=SocAlertDetail)
def get_alert(
    alert_id: UUID,
    db: Session = Depends(get_db),
    actor: SocActor = Depends(current_soc_actor),
):
    alert = service.get_alert_or_404(db, actor, alert_id)
    entities = db.query(SocAlertEntity).filter(SocAlertEntity.tenant_id == actor.tenant_id, SocAlertEntity.alert_id == alert.id).all()
    decisions = (
        db.query(SocAnalystDecision)
        .filter(SocAnalystDecision.tenant_id == actor.tenant_id, SocAnalystDecision.alert_id == alert.id)
        .order_by(SocAnalystDecision.created_at.desc())
        .all()
    )
    latest_run = (
        db.query(SocTriageRun)
        .filter(SocTriageRun.tenant_id == actor.tenant_id, SocTriageRun.alert_id == alert.id)
        .order_by(SocTriageRun.created_at.desc())
        .first()
    )
    latest_decision = decisions[0].decision if decisions else None
    return SocAlertDetail(
        id=alert.id,
        tenant_id=alert.tenant_id,
        source_alert_id=alert.source_alert_id,
        sentinel_incident_id=alert.sentinel_incident_id,
        title=alert.title,
        description=alert.description,
        severity=alert.severity,
        status=alert.status,
        rule_name=alert.rule_name,
        rule_id=alert.rule_id,
        mitre_tactics=alert.mitre_tactics or [],
        normalized_summary=alert.normalized_summary,
        last_seen_at=alert.last_seen_at,
        entity_count=len(entities),
        latest_decision=latest_decision,
        entities=[
            SocAlertEntityResponse(
                id=entity.id,
                entity_type=entity.entity_type,
                entity_value=entity.entity_value,
                display_name=entity.display_name,
                reputation_score=entity.reputation_score,
            )
            for entity in entities
        ],
        latest_triage={
            "id": str(latest_run.id),
            "recommendation": latest_run.recommendation,
            "confidence": latest_run.confidence,
            "openclaw_explanation": latest_run.openclaw_explanation,
            "safety_gates": latest_run.safety_gates,
            "iam_context": latest_run.iam_context,
            "created_at": latest_run.created_at.isoformat(),
        }
        if latest_run
        else None,
        decisions=[
            SocDecisionResponse(
                id=decision_row.id,
                decision=decision_row.decision,
                notes=decision_row.notes,
                analyst_email=decision_row.analyst_email,
                created_at=decision_row.created_at,
            )
            for decision_row in decisions
        ],
    )


@router.post("/alerts/{alert_id}/analyze", response_model=SocAnalyzeResponse)
async def analyze_alert(
    alert_id: UUID,
    db: Session = Depends(get_db),
    actor: SocActor = Depends(current_soc_actor),
):
    alert = service.get_alert_or_404(db, actor, alert_id)
    result = await service.analyze_alert(db, actor, alert)
    run = result["run"]
    return SocAnalyzeResponse(
        triage_run_id=run.id,
        recommendation=run.recommendation,
        confidence=run.confidence,
        openclaw_explanation=run.openclaw_explanation,
        safety_gates=result["gates"],
        similar_alerts=result["similar"],
        iam_context=result["iam_context"],
    )


@router.post("/alerts/{alert_id}/decision", response_model=SocDecisionResponse)
def record_decision(
    alert_id: UUID,
    body: SocDecisionRequest,
    db: Session = Depends(get_db),
    actor: SocActor = Depends(current_soc_actor),
):
    alert = service.get_alert_or_404(db, actor, alert_id)
    decision = service.record_decision(db, actor, alert, body.decision, body.notes, body.triage_run_id)
    return SocDecisionResponse(
        id=decision.id,
        decision=decision.decision,
        notes=decision.notes,
        analyst_email=decision.analyst_email,
        created_at=decision.created_at,
    )


@router.get("/stats", response_model=SocStatsResponse)
def get_stats(
    db: Session = Depends(get_db),
    actor: SocActor = Depends(current_soc_actor),
):
    return SocStatsResponse.model_validate(service.stats(db, actor))
