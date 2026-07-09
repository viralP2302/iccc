from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import crud
from app.database import get_db
from app.models import SecurityRule
from app.routers.app_reviews import current_demo_actor
from app.schemas.app_review import SecurityRuleResponse, SecurityRuleUpdate
from app.services import security_rules_service
from app.services.app_review_service import AccessReviewActor, require_admin

router = APIRouter(prefix="/security-rules", tags=["security-rules"])

# Editing the checklist is a security-team action.
SECURITY_ADMIN_ROLES = {"security_admin", "admin"}


def _to_response(rule: SecurityRule) -> SecurityRuleResponse:
    return SecurityRuleResponse(
        id=rule.id,
        key=rule.key,
        label=rule.label,
        description=rule.description,
        enabled=rule.enabled,
        severity=rule.severity,
        outcome=rule.outcome,
        threshold=rule.threshold,
        updated_by_email=rule.updated_by_email,
        updated_at=rule.updated_at,
    )


@router.get("", response_model=list[SecurityRuleResponse])
def list_rules(
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    require_admin(actor)
    return [_to_response(r) for r in security_rules_service.load_rules(db)]


@router.patch("/{rule_id}", response_model=SecurityRuleResponse)
def update_rule(
    rule_id: UUID,
    body: SecurityRuleUpdate,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    # Only the security team may retune the checklist.
    if actor.role.lower() not in SECURITY_ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Editing the security checklist requires a security admin role.")
    rule = db.get(SecurityRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Security rule not found")
    fields = body.model_dump(exclude_unset=True)
    try:
        rule = security_rules_service.update_rule(
            db,
            rule,
            enabled=body.enabled,
            severity=body.severity,
            outcome=body.outcome,
            threshold=body.threshold,
            threshold_set="threshold" in fields,
            updated_by_email=actor.email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    crud.create_audit_log(
        db,
        {
            "actor_email": actor.email,
            "actor_name": actor.name,
            "action": "security_rule_updated",
            "source": "security_checklist",
            "resource": rule.key,
            "details": (
                f"Rule '{rule.label}' set enabled={rule.enabled}, severity={rule.severity}, "
                f"outcome={rule.outcome}, threshold={rule.threshold}."
            ),
            "status": "success",
        },
    )
    return _to_response(rule)
