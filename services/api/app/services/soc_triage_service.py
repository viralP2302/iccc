from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import httpx
from fastapi import HTTPException
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app import graph_client
from app.config import settings
from app.models import (
    SocAlert,
    SocAlertEntity,
    SocAnalystDecision,
    SocEntityReputation,
    SocRuleStat,
    SocSimilarityEvidence,
    SocTriageRun,
)
from app.orchestrator import IAMOrchestrator
from app.schemas.soc_triage import SocSafetyGate, SocSimilarAlert


@dataclass(frozen=True)
class SocActor:
    email: str
    role: str
    tenant_id: str


SAFE_FALSE_POSITIVE = "likely_false_positive"
REVIEW_REQUIRED = "needs_human_review"
ESCALATE = "escalate"
HIGH_RISK_TERMS = {
    "malware",
    "ransomware",
    "exfiltration",
    "credential",
    "impossible travel",
    "privilege escalation",
    "admin consent",
    "password spray",
}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _vector_literal(values: list[float] | str) -> str:
    if isinstance(values, str):
        return values
    return "[" + ",".join(f"{float(item):.8f}" for item in values[:1536]) + "]"


def _hash_embedding(text_value: str) -> list[float]:
    digest = hashlib.sha256(text_value.encode("utf-8")).digest()
    values: list[float] = []
    for index in range(1536):
        byte = digest[index % len(digest)]
        values.append((byte / 255.0) - 0.5)
    return values


async def embed_text(text_value: str) -> list[float]:
    endpoint = (settings.azure_openai_embedding_endpoint or "").rstrip("/")
    key = settings.azure_openai_embedding_key
    deployment = settings.azure_openai_embedding_deployment
    api_version = settings.azure_openai_embedding_api_version
    if not endpoint or not key:
        # Local fallback keeps sample/demo ingestion functional. Production should
        # configure Azure OpenAI so semantic ranking is meaningful.
        return _hash_embedding(text_value)

    url = f"{endpoint}/openai/deployments/{deployment}/embeddings?api-version={api_version}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            url,
            headers={"api-key": key, "Content-Type": "application/json"},
            json={"input": text_value, "model": "text-embedding-3-small"},
        )
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"Azure OpenAI embedding failed: {response.text}")
    payload = response.json()
    embedding = payload.get("data", [{}])[0].get("embedding")
    if not isinstance(embedding, list) or len(embedding) != 1536:
        raise HTTPException(status_code=502, detail="Azure OpenAI returned an invalid embedding vector.")
    return [float(value) for value in embedding]


def extract_entities(payload: dict[str, Any]) -> list[dict[str, str]]:
    raw_entities = payload.get("Entities") or payload.get("entities") or payload.get("EntitiesJson") or []
    if isinstance(raw_entities, str):
        try:
            raw_entities = json.loads(raw_entities)
        except json.JSONDecodeError:
            raw_entities = []
    entities: list[dict[str, str]] = []
    if isinstance(raw_entities, list):
        for item in raw_entities:
            if not isinstance(item, dict):
                continue
            kind = str(item.get("Type") or item.get("type") or item.get("Kind") or "entity")
            value = (
                item.get("Name")
                or item.get("name")
                or item.get("Address")
                or item.get("UPNSuffix")
                or item.get("UserPrincipalName")
                or item.get("HostName")
                or item.get("DnsDomain")
                or item.get("AadUserId")
            )
            if value:
                entities.append({"entity_type": kind.lower(), "entity_value": str(value), "display_name": str(value)})

    text_blob = " ".join(str(payload.get(key) or "") for key in ["Title", "AlertName", "Description", "CompromisedEntity"])
    for email in sorted(set(re.findall(r"[\w.\-]+@[\w.\-]+", text_blob))):
        entities.append({"entity_type": "account", "entity_value": email, "display_name": email})
    for ip in sorted(set(re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text_blob))):
        entities.append({"entity_type": "ip", "entity_value": ip, "display_name": ip})

    deduped: dict[tuple[str, str], dict[str, str]] = {}
    for entity in entities:
        key = (entity["entity_type"].lower(), entity["entity_value"].lower())
        deduped[key] = entity
    return list(deduped.values())


def normalize_sentinel_row(row: dict[str, Any]) -> dict[str, Any]:
    source_id = str(
        row.get("SystemAlertId")
        or row.get("IncidentNumber")
        or row.get("AlertLink")
        or row.get("_ItemId")
        or hashlib.sha1(json.dumps(row, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    )
    title = str(row.get("AlertName") or row.get("Title") or row.get("IncidentName") or "Sentinel alert")
    severity = str(row.get("AlertSeverity") or row.get("Severity") or "Medium").lower()
    rule_name = row.get("AlertRule") or row.get("ProviderName") or row.get("ProductName") or row.get("RuleName")
    description = row.get("Description") or row.get("ExtendedProperties") or ""
    entities = extract_entities(row)
    normalized_summary = "\n".join(
        [
            f"Title: {title}",
            f"Severity: {severity}",
            f"Rule: {rule_name or 'Unknown'}",
            f"Description: {str(description)[:1200]}",
            "Entities: " + ", ".join(f"{item['entity_type']}={item['entity_value']}" for item in entities[:20]),
        ]
    )
    return {
        "source_alert_id": source_id,
        "sentinel_incident_id": str(row.get("IncidentNumber") or row.get("IncidentName") or "") or None,
        "title": title,
        "description": str(description) if description else None,
        "severity": severity,
        "status": str(row.get("Status") or row.get("AlertStatus") or "new"),
        "rule_name": str(rule_name) if rule_name else None,
        "rule_id": str(row.get("AlertRuleId") or row.get("RuleId") or "") or None,
        "mitre_tactics": row.get("Tactics") if isinstance(row.get("Tactics"), list) else [],
        "entities": entities,
        "raw_payload": row,
        "normalized_summary": normalized_summary,
        "first_seen_at": _parse_dt(row.get("StartTime") or row.get("TimeGenerated")),
        "last_seen_at": _parse_dt(row.get("EndTime") or row.get("TimeGenerated")),
    }


async def fetch_sentinel_alerts(token: str, lookback_hours: int, limit: int) -> list[dict[str, Any]]:
    workspace_id = settings.soc_sentinel_workspace_id
    if not workspace_id:
        raise HTTPException(status_code=400, detail="SOC_SENTINEL_WORKSPACE_ID is not configured.")
    query = f"""
SecurityAlert
| where TimeGenerated > ago({lookback_hours}h)
| project TimeGenerated, SystemAlertId, AlertName, AlertSeverity, Description, ProviderName, ProductName, AlertRule, AlertRuleId, Status, Entities, Tactics, CompromisedEntity
| order by TimeGenerated desc
| take {limit}
""".strip()
    url = f"https://api.loganalytics.io/v1/workspaces/{workspace_id}/query"
    async with httpx.AsyncClient(timeout=45.0) as client:
        response = await client.post(url, headers={"Authorization": f"Bearer {token}"}, json={"query": query})
    if response.status_code >= 400:
        raise HTTPException(status_code=response.status_code, detail=f"Sentinel query failed: {response.text}")
    payload = response.json()
    tables = payload.get("tables") or []
    if not tables:
        return []
    columns = [column["name"] for column in tables[0].get("columns", [])]
    rows = tables[0].get("rows", [])
    return [dict(zip(columns, row)) for row in rows]


def _upsert_rule_stats(db: Session, alert: SocAlert) -> None:
    if not alert.rule_name:
        return
    stat = (
        db.query(SocRuleStat)
        .filter(SocRuleStat.tenant_id == alert.tenant_id, SocRuleStat.rule_name == alert.rule_name)
        .first()
    )
    if stat is None:
        stat = SocRuleStat(tenant_id=alert.tenant_id, rule_name=alert.rule_name)
        db.add(stat)
    stat.total_seen = int(stat.total_seen or 0) + 1
    stat.last_seen_at = alert.last_seen_at or alert.ingested_at
    stat.updated_at = datetime.utcnow()


def _upsert_entity_reputation(db: Session, tenant_id: str, entity: dict[str, str], last_seen: datetime | None) -> None:
    value = entity["entity_value"]
    is_privileged = any(token in value.lower() for token in ("admin", "root", "privileged", "global"))
    reputation = (
        db.query(SocEntityReputation)
        .filter(
            SocEntityReputation.tenant_id == tenant_id,
            SocEntityReputation.entity_type == entity["entity_type"],
            SocEntityReputation.entity_value == value,
        )
        .first()
    )
    if reputation is None:
        reputation = SocEntityReputation(tenant_id=tenant_id, entity_type=entity["entity_type"], entity_value=value)
        db.add(reputation)
    reputation.seen_count = int(reputation.seen_count or 0) + 1
    reputation.is_privileged = bool(reputation.is_privileged or is_privileged)
    reputation.last_seen_at = last_seen
    reputation.updated_at = datetime.utcnow()


async def sync_sentinel(db: Session, actor: SocActor, token: str | None, lookback_hours: int, limit: int) -> dict[str, int | str | bool]:
    resolved_token = token or settings.soc_sentinel_access_token
    if not resolved_token:
        raise HTTPException(status_code=400, detail="Sentinel delegated token is required via X-Sentinel-Token or SOC_SENTINEL_ACCESS_TOKEN.")

    rows = await fetch_sentinel_alerts(resolved_token, lookback_hours, limit)
    imported = 0
    updated = 0
    for row in rows:
        normalized = normalize_sentinel_row(row)
        embedding = await embed_text(normalized["normalized_summary"])
        alert = (
            db.query(SocAlert)
            .filter(
                SocAlert.tenant_id == actor.tenant_id,
                SocAlert.source_system == "sentinel",
                SocAlert.source_alert_id == normalized["source_alert_id"],
            )
            .first()
        )
        if alert is None:
            alert = SocAlert(
                tenant_id=actor.tenant_id,
                source_alert_id=normalized["source_alert_id"],
                title=normalized["title"],
                description=normalized["description"],
                severity=normalized["severity"],
                status=normalized["status"],
                rule_name=normalized["rule_name"],
                rule_id=normalized["rule_id"],
                sentinel_incident_id=normalized["sentinel_incident_id"],
                mitre_tactics=normalized["mitre_tactics"],
                entities_json=normalized["entities"],
                raw_payload=normalized["raw_payload"],
                normalized_summary=normalized["normalized_summary"],
                embedding=embedding,
                first_seen_at=normalized["first_seen_at"],
                last_seen_at=normalized["last_seen_at"],
            )
            db.add(alert)
            db.flush()
            imported += 1
        else:
            alert.title = normalized["title"]
            alert.description = normalized["description"]
            alert.severity = normalized["severity"]
            alert.status = normalized["status"]
            alert.rule_name = normalized["rule_name"]
            alert.rule_id = normalized["rule_id"]
            alert.mitre_tactics = normalized["mitre_tactics"]
            alert.entities_json = normalized["entities"]
            alert.raw_payload = normalized["raw_payload"]
            alert.normalized_summary = normalized["normalized_summary"]
            alert.embedding = embedding
            alert.last_seen_at = normalized["last_seen_at"]
            alert.updated_at = datetime.utcnow()
            db.query(SocAlertEntity).filter(SocAlertEntity.alert_id == alert.id).delete(synchronize_session=False)
            updated += 1

        for entity in normalized["entities"]:
            db.add(
                SocAlertEntity(
                    tenant_id=actor.tenant_id,
                    alert_id=alert.id,
                    entity_type=entity["entity_type"],
                    entity_value=entity["entity_value"],
                    display_name=entity.get("display_name"),
                )
            )
            _upsert_entity_reputation(db, actor.tenant_id, entity, alert.last_seen_at)
        _upsert_rule_stats(db, alert)

    db.commit()
    return {"ok": True, "imported": imported, "updated": updated, "skipped": 0, "message": f"Synced {len(rows)} Sentinel alert(s)."}


def list_alerts(db: Session, actor: SocActor, severity: str | None, rule: str | None, entity: str | None, decision: str | None) -> tuple[list[dict], int]:
    query = db.query(SocAlert).filter(SocAlert.tenant_id == actor.tenant_id)
    if severity and severity != "all":
        query = query.filter(SocAlert.severity == severity.lower())
    if rule:
        query = query.filter(SocAlert.rule_name.ilike(f"%{rule}%"))
    if entity:
        query = query.join(SocAlertEntity, SocAlertEntity.alert_id == SocAlert.id).filter(SocAlertEntity.entity_value.ilike(f"%{entity}%"))
    alerts = query.order_by(SocAlert.last_seen_at.desc().nullslast(), SocAlert.ingested_at.desc()).limit(100).all()
    response: list[dict] = []
    for alert in alerts:
        latest_decision = (
            db.query(SocAnalystDecision)
            .filter(SocAnalystDecision.tenant_id == actor.tenant_id, SocAnalystDecision.alert_id == alert.id)
            .order_by(SocAnalystDecision.created_at.desc())
            .first()
        )
        if decision and decision != "all" and (latest_decision.decision if latest_decision else None) != decision:
            continue
        entity_count = db.query(func.count(SocAlertEntity.id)).filter(SocAlertEntity.alert_id == alert.id).scalar() or 0
        response.append({"alert": alert, "entity_count": entity_count, "latest_decision": latest_decision.decision if latest_decision else None})
    return response, len(response)


def get_alert_or_404(db: Session, actor: SocActor, alert_id: UUID) -> SocAlert:
    alert = db.query(SocAlert).filter(SocAlert.tenant_id == actor.tenant_id, SocAlert.id == alert_id).first()
    if alert is None:
        raise HTTPException(status_code=404, detail="SOC alert not found")
    return alert


def safety_gates(db: Session, actor: SocActor, alert: SocAlert) -> list[SocSafetyGate]:
    text_blob = f"{alert.title} {alert.description or ''} {alert.rule_name or ''}".lower()
    entities = db.query(SocAlertEntity).filter(SocAlertEntity.alert_id == alert.id).all()
    privileged_entity = any(
        entity.entity_type in {"account", "user"} and any(token in entity.entity_value.lower() for token in ("admin", "root", "privileged", "global"))
        for entity in entities
    )
    rule_seen = 0
    if alert.rule_name:
        stat = db.query(SocRuleStat).filter(SocRuleStat.tenant_id == actor.tenant_id, SocRuleStat.rule_name == alert.rule_name).first()
        rule_seen = stat.total_seen if stat else 0
    gates = [
        SocSafetyGate(key="severity", label="High severity", triggered=alert.severity.lower() in {"high", "critical"}, detail=f"Severity is {alert.severity}."),
        SocSafetyGate(key="privileged_entity", label="Privileged entity", triggered=privileged_entity, detail="Admin or privileged entity pattern detected." if privileged_entity else "No privileged entity pattern detected."),
        SocSafetyGate(key="threat_terms", label="High-impact threat pattern", triggered=any(term in text_blob for term in HIGH_RISK_TERMS), detail="Threat wording requires analyst review."),
        SocSafetyGate(key="first_seen", label="First-seen rule", triggered=rule_seen <= 1, detail=f"Rule seen {rule_seen} time(s) in local memory."),
    ]
    return gates


def _structured_score(alert: SocAlert, candidate: SocAlert) -> float:
    score = 0.0
    if alert.rule_name and candidate.rule_name and alert.rule_name == candidate.rule_name:
        score += 0.25
    if alert.severity == candidate.severity:
        score += 0.1
    alert_entities = {f"{item.get('entity_type')}:{item.get('entity_value')}" for item in alert.entities_json or []}
    candidate_entities = {f"{item.get('entity_type')}:{item.get('entity_value')}" for item in candidate.entities_json or []}
    if alert_entities and candidate_entities:
        score += min(0.25, len(alert_entities & candidate_entities) * 0.05)
    return round(score, 3)


def similar_alerts(db: Session, actor: SocActor, alert: SocAlert, limit: int = 5) -> list[SocSimilarAlert]:
    if alert.embedding is None:
        return []
    rows = db.execute(
        text(
            """
            SELECT id, 1 - (embedding <=> CAST(:embedding AS vector)) AS similarity_score
            FROM soc_alerts
            WHERE tenant_id = :tenant_id
              AND id != :alert_id
              AND embedding IS NOT NULL
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
            """
        ),
        {
            "tenant_id": actor.tenant_id,
            "alert_id": str(alert.id),
            "embedding": _vector_literal(alert.embedding),
            "limit": limit,
        },
    ).all()
    results: list[SocSimilarAlert] = []
    for row in rows:
        candidate = db.query(SocAlert).filter(SocAlert.id == row.id, SocAlert.tenant_id == actor.tenant_id).first()
        if candidate is None:
            continue
        prior = (
            db.query(SocAnalystDecision)
            .filter(SocAnalystDecision.tenant_id == actor.tenant_id, SocAnalystDecision.alert_id == candidate.id)
            .order_by(SocAnalystDecision.created_at.desc())
            .first()
        )
        results.append(
            SocSimilarAlert(
                alert_id=candidate.id,
                title=candidate.title,
                severity=candidate.severity,
                rule_name=candidate.rule_name,
                similarity_score=round(float(row.similarity_score or 0), 3),
                structured_match_score=_structured_score(alert, candidate),
                prior_decision=prior.decision if prior else None,
                prior_notes=prior.notes if prior else None,
                last_seen_at=candidate.last_seen_at,
            )
        )
    return results


def _recommendation(gates: list[SocSafetyGate], similar: list[SocSimilarAlert]) -> tuple[str, str]:
    if any(gate.triggered for gate in gates):
        return (ESCALATE if any(gate.key in {"severity", "threat_terms", "privileged_entity"} and gate.triggered for gate in gates) else REVIEW_REQUIRED, "medium")
    false_positive_memory = [item for item in similar if item.prior_decision == "false_positive" and item.similarity_score >= 0.78]
    if len(false_positive_memory) >= 2:
        return (SAFE_FALSE_POSITIVE, "high")
    if false_positive_memory:
        return (REVIEW_REQUIRED, "medium")
    return (REVIEW_REQUIRED, "low")


def iam_context_for_alert(db: Session, alert: SocAlert) -> dict:
    context: dict[str, Any] = {"users": [], "warnings": []}
    entities = db.query(SocAlertEntity).filter(SocAlertEntity.alert_id == alert.id, SocAlertEntity.entity_type.in_(["account", "user"])).limit(3).all()
    for entity in entities:
        if "@" not in entity.entity_value:
            continue
        try:
            entitlements = graph_client.get_user_entitlements(entity.entity_value)
            context["users"].append(
                {
                    "email": entity.entity_value,
                    "apps_count": len(entitlements.get("applications", []) or []),
                    "groups_count": (entitlements.get("evidence_summary") or {}).get("transitive_group_count"),
                    "monthly_cost": (entitlements.get("cost_summary") or {}).get("total_monthly_cost"),
                }
            )
        except Exception as exc:
            context["warnings"].append(f"IAM lookup failed for {entity.entity_value}: {exc}")
    return context


async def analyze_alert(db: Session, actor: SocActor, alert: SocAlert) -> dict:
    gates = safety_gates(db, actor, alert)
    similar = similar_alerts(db, actor, alert)
    recommendation, confidence = _recommendation(gates, similar)
    iam_context = iam_context_for_alert(db, alert)
    evidence_package = {
        "alert": {
            "title": alert.title,
            "severity": alert.severity,
            "rule_name": alert.rule_name,
            "summary": alert.normalized_summary,
        },
        "safety_gates": [gate.model_dump() for gate in gates],
        "similar_alerts": [item.model_dump(mode="json") for item in similar],
        "iam_context": iam_context,
        "candidate_recommendation": recommendation,
        "confidence": confidence,
    }
    prompt = (
        "You are a SOC triage evidence explainer. Use only the provided evidence. "
        "Do not invent facts. Do not tell the analyst to auto-close anything. "
        "Explain whether the local memory supports likely false positive, human review, or escalation.\n\n"
        f"EVIDENCE:\n{json.dumps(evidence_package, default=str, indent=2)}"
    )
    explanation = await IAMOrchestrator()._call_openclaw_text(prompt, f"soc-triage:{alert.id}")
    if not explanation:
        raise HTTPException(status_code=503, detail="OpenClaw is required for SOC analysis and is currently unavailable.")
    run = SocTriageRun(
        tenant_id=actor.tenant_id,
        alert_id=alert.id,
        analyst_email=actor.email,
        recommendation=recommendation,
        confidence=confidence,
        openclaw_explanation=explanation,
        safety_gates=[gate.model_dump() for gate in gates],
        iam_context=iam_context,
        evidence_snapshot=evidence_package,
    )
    db.add(run)
    db.flush()
    for item in similar:
        db.add(
            SocSimilarityEvidence(
                tenant_id=actor.tenant_id,
                triage_run_id=run.id,
                alert_id=alert.id,
                similar_alert_id=item.alert_id,
                similarity_score=item.similarity_score,
                structured_match_score=item.structured_match_score,
                prior_decision=item.prior_decision,
                prior_notes=item.prior_notes,
            )
        )
    db.commit()
    db.refresh(run)
    return {"run": run, "gates": gates, "similar": similar, "iam_context": iam_context}


def record_decision(db: Session, actor: SocActor, alert: SocAlert, decision: str, notes: str | None, triage_run_id: UUID | None) -> SocAnalystDecision:
    run = None
    if triage_run_id is not None:
        run = db.query(SocTriageRun).filter(SocTriageRun.tenant_id == actor.tenant_id, SocTriageRun.id == triage_run_id).first()
    evidence_ids = []
    if run is not None:
        evidence_ids = [
            str(row.id)
            for row in db.query(SocSimilarityEvidence.id)
            .filter(SocSimilarityEvidence.tenant_id == actor.tenant_id, SocSimilarityEvidence.triage_run_id == run.id)
            .all()
        ]
    record = SocAnalystDecision(
        tenant_id=actor.tenant_id,
        alert_id=alert.id,
        triage_run_id=run.id if run is not None else None,
        analyst_email=actor.email,
        decision=decision,
        notes=notes,
        recommendation_snapshot={
            "recommendation": run.recommendation if run else None,
            "confidence": run.confidence if run else None,
            "safety_gates": run.safety_gates if run else [],
        },
        evidence_ids=evidence_ids,
    )
    db.add(record)
    if alert.rule_name:
        stat = db.query(SocRuleStat).filter(SocRuleStat.tenant_id == actor.tenant_id, SocRuleStat.rule_name == alert.rule_name).first()
        if stat:
            if decision == "false_positive":
                stat.false_positive_count = int(stat.false_positive_count or 0) + 1
            if decision == "true_positive":
                stat.true_positive_count = int(stat.true_positive_count or 0) + 1
    for entity in db.query(SocAlertEntity).filter(SocAlertEntity.alert_id == alert.id).all():
        rep = (
            db.query(SocEntityReputation)
            .filter(
                SocEntityReputation.tenant_id == actor.tenant_id,
                SocEntityReputation.entity_type == entity.entity_type,
                SocEntityReputation.entity_value == entity.entity_value,
            )
            .first()
        )
        if rep:
            if decision == "false_positive":
                rep.false_positive_count = int(rep.false_positive_count or 0) + 1
            if decision == "true_positive":
                rep.true_positive_count = int(rep.true_positive_count or 0) + 1
    db.commit()
    db.refresh(record)
    return record


def stats(db: Session, actor: SocActor) -> dict[str, float | int]:
    total_alerts = db.query(func.count(SocAlert.id)).filter(SocAlert.tenant_id == actor.tenant_id).scalar() or 0
    high_open = (
        db.query(func.count(SocAlert.id))
        .filter(SocAlert.tenant_id == actor.tenant_id, SocAlert.severity.in_(["high", "critical"]), SocAlert.status != "closed")
        .scalar()
        or 0
    )
    decisions = db.query(func.count(SocAnalystDecision.id)).filter(SocAnalystDecision.tenant_id == actor.tenant_id).scalar() or 0
    false_positive = (
        db.query(func.count(SocAnalystDecision.id))
        .filter(SocAnalystDecision.tenant_id == actor.tenant_id, SocAnalystDecision.decision == "false_positive")
        .scalar()
        or 0
    )
    rules_seen = db.query(func.count(SocRuleStat.id)).filter(SocRuleStat.tenant_id == actor.tenant_id).scalar() or 0
    return {
        "total_alerts": int(total_alerts),
        "high_severity_open": int(high_open),
        "decisions_recorded": int(decisions),
        "false_positive_rate": round((false_positive / decisions) * 100, 1) if decisions else 0,
        "rules_seen": int(rules_seen),
    }


async def seed_sample_alerts(db: Session, actor: SocActor) -> int:
    if not settings.demo_mode:
        raise HTTPException(status_code=403, detail="Sample SOC alerts are only available when DEMO_MODE=true.")

    rows = [
        {
            "SystemAlertId": "sample-001",
            "AlertName": "Impossible travel activity for demo.user@example.com",
            "AlertSeverity": "Medium",
            "Description": "User signed in from two distant geographies within a short time window.",
            "AlertRule": "Impossible travel",
            "Status": "New",
            "TimeGenerated": _now_utc().isoformat(),
            "Entities": [{"Type": "account", "Name": "demo.user@example.com"}],
        },
        {
            "SystemAlertId": "sample-002",
            "AlertName": "Repeated sign-in failure from known lab IP",
            "AlertSeverity": "Low",
            "Description": "Multiple failed sign-ins observed from 10.10.15.7 against student accounts.",
            "AlertRule": "Password spray detection",
            "Status": "Closed",
            "TimeGenerated": (_now_utc() - timedelta(days=5)).isoformat(),
            "Entities": [{"Type": "ip", "Address": "10.10.15.7"}],
        },
        {
            "SystemAlertId": "sample-003",
            "AlertName": "Repeated sign-in failure from known lab IP",
            "AlertSeverity": "Low",
            "Description": "Similar failed sign-in pattern from 10.10.15.7 was previously closed as false positive.",
            "AlertRule": "Password spray detection",
            "Status": "Closed",
            "TimeGenerated": (_now_utc() - timedelta(days=10)).isoformat(),
            "Entities": [{"Type": "ip", "Address": "10.10.15.7"}],
        },
    ]
    count = 0
    for row in rows:
        normalized = normalize_sentinel_row(row)
        if db.query(SocAlert).filter(SocAlert.tenant_id == actor.tenant_id, SocAlert.source_alert_id == normalized["source_alert_id"]).first():
            continue
        embedding = await embed_text(normalized["normalized_summary"])
        alert = SocAlert(
            tenant_id=actor.tenant_id,
            source_alert_id=normalized["source_alert_id"],
            title=normalized["title"],
            description=normalized["description"],
            severity=normalized["severity"],
            status=normalized["status"],
            rule_name=normalized["rule_name"],
            rule_id=normalized["rule_id"],
            sentinel_incident_id=normalized["sentinel_incident_id"],
            mitre_tactics=normalized["mitre_tactics"],
            entities_json=normalized["entities"],
            raw_payload=normalized["raw_payload"],
            normalized_summary=normalized["normalized_summary"],
            embedding=embedding,
            first_seen_at=normalized["first_seen_at"],
            last_seen_at=normalized["last_seen_at"],
        )
        db.add(alert)
        db.flush()
        for entity in normalized["entities"]:
            db.add(SocAlertEntity(tenant_id=actor.tenant_id, alert_id=alert.id, entity_type=entity["entity_type"], entity_value=entity["entity_value"], display_name=entity.get("display_name")))
        _upsert_rule_stats(db, alert)
        count += 1
        if row["SystemAlertId"] in {"sample-002", "sample-003"}:
            db.add(SocAnalystDecision(tenant_id=actor.tenant_id, alert_id=alert.id, analyst_email=actor.email, decision="false_positive", notes="Sample memory: known lab IP generated repeated benign failures."))
    db.commit()
    return count
