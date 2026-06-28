from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app import crud, graph_client
from app.config import settings
from app.models import AccessRequest, AccessReviewAssignment, AccessReviewCampaign, AccessReviewItem
from app.schemas.access_review import (
    AccessReviewAssignmentDetail,
    AccessReviewAssignmentSummary,
    AccessReviewCampaignCreate,
    AccessReviewCampaignDetail,
    AccessReviewCampaignSummary,
    AccessReviewItemResponse,
    AccessReviewRevieweeGroup,
)


@dataclass(frozen=True)
class AccessReviewActor:
    email: str
    name: str
    role: str


ADMIN_ROLES = {"it_admin", "application_admin", "security_admin", "admin"}
DECISION_VALUES = {"keep", "revoke", "escalate"}
COMPLETED_CASE_STATUSES = {"approved", "completed"}


def is_admin(actor: AccessReviewActor) -> bool:
    return actor.role.lower() in ADMIN_ROLES


def require_admin(actor: AccessReviewActor) -> None:
    if not is_admin(actor):
        raise HTTPException(status_code=403, detail="Access review administration requires an admin role.")


def _now() -> datetime:
    return datetime.utcnow()


def _display_name_from_email(email: str) -> str:
    local = email.split("@", 1)[0]
    return " ".join(part.capitalize() for part in re.split(r"[._-]+", local) if part) or email


def _split_apps(value: str | None) -> list[str]:
    if not value:
        return ["Workflow package"]
    parts = [part.strip() for part in re.split(r",|;", value) if part.strip()]
    return parts or [value.strip()]


def _generate_ai_suggestion(application: str, permission_level: str | None, request: AccessRequest) -> tuple[str, str]:
    haystack = f"{application} {permission_level or ''} {request.business_justification or ''}".lower()
    if any(token in haystack for token in ("admin", "owner", "privileged", "root", "global administrator")):
        return ("escalate", "Privileged access should be manually reviewed before certification.")
    if any(token in haystack for token in ("zoom-prod", "old", "legacy", "unused", "trial")):
        return ("revoke", "Access appears review-worthy based on naming and historical usage signals.")
    if request.workflow_type == "offboarding" or request.request_type == "remove_access":
        return ("revoke", "The source request is a removal/offboarding workflow.")
    return ("keep", "No elevated or stale-access signal was found in the available request evidence.")


def _campaign_counts(db: Session, campaign_id: UUID) -> dict[str, int]:
    item_count = db.query(func.count(AccessReviewItem.id)).filter(AccessReviewItem.campaign_id == campaign_id).scalar() or 0
    decided_count = (
        db.query(func.count(AccessReviewItem.id))
        .filter(AccessReviewItem.campaign_id == campaign_id, AccessReviewItem.decision.isnot(None))
        .scalar()
        or 0
    )
    revoke_count = (
        db.query(func.count(AccessReviewItem.id))
        .filter(AccessReviewItem.campaign_id == campaign_id, AccessReviewItem.decision == "revoke")
        .scalar()
        or 0
    )
    pending_revoke_count = (
        db.query(func.count(AccessReviewItem.id))
        .filter(
            AccessReviewItem.campaign_id == campaign_id,
            AccessReviewItem.decision == "revoke",
            AccessReviewItem.revoke_case_number.is_(None),
        )
        .scalar()
        or 0
    )
    assignment_count = (
        db.query(func.count(AccessReviewAssignment.id))
        .filter(AccessReviewAssignment.campaign_id == campaign_id)
        .scalar()
        or 0
    )
    return {
        "assignment_count": int(assignment_count),
        "item_count": int(item_count),
        "decided_count": int(decided_count),
        "revoke_count": int(revoke_count),
        "pending_revoke_count": int(pending_revoke_count),
        "progress_pct": int(round((decided_count / item_count) * 100)) if item_count else 0,
    }


def _assignment_counts(db: Session, assignment_id: UUID) -> dict[str, int]:
    items = db.query(AccessReviewItem).filter(AccessReviewItem.assignment_id == assignment_id).all()
    item_count = len(items)
    decided_count = sum(1 for item in items if item.decision)
    revoke_count = sum(1 for item in items if item.decision == "revoke")
    reviewee_count = len({item.reviewee_email.lower() for item in items})
    return {
        "reviewee_count": reviewee_count,
        "item_count": item_count,
        "decided_count": decided_count,
        "revoke_count": revoke_count,
        "progress_pct": int(round((decided_count / item_count) * 100)) if item_count else 0,
    }


def campaign_summary(db: Session, campaign: AccessReviewCampaign) -> AccessReviewCampaignSummary:
    counts = _campaign_counts(db, campaign.id)
    return AccessReviewCampaignSummary(
        id=campaign.id,
        name=campaign.name,
        scope_type=campaign.scope_type,
        scope_value=campaign.scope_value,
        status=campaign.status,
        due_date=campaign.due_date,
        created_by_email=campaign.created_by_email,
        created_by_name=campaign.created_by_name,
        launched_at=campaign.launched_at,
        completed_at=campaign.completed_at,
        created_at=campaign.created_at,
        updated_at=campaign.updated_at,
        **counts,
    )


def assignment_summary(db: Session, assignment: AccessReviewAssignment) -> AccessReviewAssignmentSummary:
    counts = _assignment_counts(db, assignment.id)
    return AccessReviewAssignmentSummary(
        id=assignment.id,
        campaign_id=assignment.campaign_id,
        reviewer_email=assignment.reviewer_email,
        reviewer_name=assignment.reviewer_name,
        status=assignment.status,
        due_at=assignment.due_at,
        reminder_count=assignment.reminder_count,
        last_reminded_at=assignment.last_reminded_at,
        submitted_at=assignment.submitted_at,
        **counts,
    )


def item_response(item: AccessReviewItem) -> AccessReviewItemResponse:
    return AccessReviewItemResponse(
        id=item.id,
        campaign_id=item.campaign_id,
        assignment_id=item.assignment_id,
        source_access_request_id=item.source_access_request_id,
        reviewee_email=item.reviewee_email,
        reviewee_name=item.reviewee_name,
        application=item.application,
        permission_level=item.permission_level,
        access_source=item.access_source,
        last_used_at=item.last_used_at,
        ai_suggestion=item.ai_suggestion,
        ai_reason=item.ai_reason,
        decision=item.decision,
        decision_note=item.decision_note,
        decided_at=item.decided_at,
        revoke_case_number=item.revoke_case_number,
        revoke_executed_at=item.revoke_executed_at,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def list_campaigns(db: Session) -> list[AccessReviewCampaignSummary]:
    campaigns = db.query(AccessReviewCampaign).order_by(AccessReviewCampaign.created_at.desc()).all()
    return [campaign_summary(db, campaign) for campaign in campaigns]


def get_campaign_or_404(db: Session, campaign_id: UUID) -> AccessReviewCampaign:
    campaign = db.query(AccessReviewCampaign).filter(AccessReviewCampaign.id == campaign_id).first()
    if campaign is None:
        raise HTTPException(status_code=404, detail="Access review campaign not found")
    return campaign


def campaign_detail(db: Session, campaign: AccessReviewCampaign) -> AccessReviewCampaignDetail:
    assignments = (
        db.query(AccessReviewAssignment)
        .filter(AccessReviewAssignment.campaign_id == campaign.id)
        .order_by(AccessReviewAssignment.reviewer_name.asc())
        .all()
    )
    revoke_items = (
        db.query(AccessReviewItem)
        .filter(
            AccessReviewItem.campaign_id == campaign.id,
            AccessReviewItem.decision == "revoke",
            AccessReviewItem.revoke_case_number.is_(None),
        )
        .order_by(AccessReviewItem.reviewee_name.asc(), AccessReviewItem.application.asc())
        .all()
    )
    summary = campaign_summary(db, campaign)
    return AccessReviewCampaignDetail(
        **summary.model_dump(),
        assignments=[assignment_summary(db, assignment) for assignment in assignments],
        revoke_queue=[item_response(item) for item in revoke_items],
    )


def _scoped_access_requests(db: Session, body: AccessReviewCampaignCreate) -> list[AccessRequest]:
    query = db.query(AccessRequest).filter(
        AccessRequest.status.in_(COMPLETED_CASE_STATUSES),
        AccessRequest.request_type == "add_access",
        AccessRequest.application.isnot(None),
    )
    if body.scope_type == "user" and body.scope_value:
        query = query.filter(AccessRequest.employee_email.ilike(body.scope_value))
    elif body.scope_type == "manager" and body.scope_value:
        query = query.filter(AccessRequest.assigned_to_email.ilike(body.scope_value))
    elif body.scope_type == "group" and body.scope_value:
        query = query.filter(
            or_(
                AccessRequest.employee_department.ilike(f"%{body.scope_value}%"),
                AccessRequest.application.ilike(f"%{body.scope_value}%"),
            )
        )
    return query.order_by(AccessRequest.employee_name.asc(), AccessRequest.created_at.desc()).limit(500).all()


def _resolve_reviewer(request: AccessRequest, actor: AccessReviewActor) -> tuple[str, str]:
    manager = graph_client.get_user_manager(request.employee_email)
    email = manager.get("email") or request.assigned_to_email or actor.email
    name = manager.get("display_name") or request.assigned_to_name or _display_name_from_email(email)
    return (email, name)


def create_campaign(db: Session, body: AccessReviewCampaignCreate, actor: AccessReviewActor) -> AccessReviewCampaignDetail:
    require_admin(actor)
    now = _now()
    campaign = AccessReviewCampaign(
        name=body.name.strip(),
        scope_type=body.scope_type,
        scope_value=body.scope_value,
        status=body.status,
        due_date=body.due_date,
        created_by_email=actor.email,
        created_by_name=actor.name,
        launched_at=now if body.status == "active" else None,
    )
    db.add(campaign)
    db.flush()

    assignments_by_reviewer: dict[str, AccessReviewAssignment] = {}
    for request in _scoped_access_requests(db, body):
        reviewer_email, reviewer_name = _resolve_reviewer(request, actor)
        assignment = assignments_by_reviewer.get(reviewer_email.lower())
        if assignment is None:
            assignment = AccessReviewAssignment(
                campaign_id=campaign.id,
                reviewer_email=reviewer_email,
                reviewer_name=reviewer_name,
                due_at=body.due_date,
            )
            db.add(assignment)
            db.flush()
            assignments_by_reviewer[reviewer_email.lower()] = assignment

        for application in _split_apps(request.application):
            suggestion, reason = _generate_ai_suggestion(application, request.permission_level, request)
            db.add(
                AccessReviewItem(
                    campaign_id=campaign.id,
                    assignment_id=assignment.id,
                    source_access_request_id=request.id,
                    reviewee_email=request.employee_email,
                    reviewee_name=request.employee_name,
                    application=application,
                    permission_level=request.permission_level,
                    ai_suggestion=suggestion,
                    ai_reason=reason,
                )
            )

    db.commit()
    db.refresh(campaign)
    return campaign_detail(db, campaign)


def get_assignment_or_404(db: Session, assignment_id: UUID) -> AccessReviewAssignment:
    assignment = db.query(AccessReviewAssignment).filter(AccessReviewAssignment.id == assignment_id).first()
    if assignment is None:
        raise HTTPException(status_code=404, detail="Access review assignment not found")
    return assignment


def ensure_assignment_access(assignment: AccessReviewAssignment, actor: AccessReviewActor) -> None:
    if is_admin(actor):
        return
    if assignment.reviewer_email.lower() != actor.email.lower():
        raise HTTPException(status_code=403, detail="This review is assigned to a different reviewer.")


def list_my_reviews(db: Session, actor: AccessReviewActor) -> list[AccessReviewAssignmentSummary]:
    query = db.query(AccessReviewAssignment)
    if not is_admin(actor):
        query = query.filter(AccessReviewAssignment.reviewer_email.ilike(actor.email))
    assignments = query.order_by(AccessReviewAssignment.updated_at.desc()).all()
    return [assignment_summary(db, assignment) for assignment in assignments]


def assignment_detail(db: Session, assignment: AccessReviewAssignment) -> AccessReviewAssignmentDetail:
    campaign = get_campaign_or_404(db, assignment.campaign_id)
    items = (
        db.query(AccessReviewItem)
        .filter(AccessReviewItem.assignment_id == assignment.id)
        .order_by(AccessReviewItem.reviewee_name.asc(), AccessReviewItem.application.asc())
        .all()
    )
    grouped: dict[str, list[AccessReviewItem]] = defaultdict(list)
    for item in items:
        grouped[item.reviewee_email].append(item)

    reviewees: list[AccessReviewRevieweeGroup] = []
    for email, group_items in grouped.items():
        first = group_items[0]
        decided_count = sum(1 for item in group_items if item.decision)
        revoke_count = sum(1 for item in group_items if item.decision == "revoke")
        escalate_count = sum(1 for item in group_items if item.decision == "escalate")
        suggested_revoke_count = sum(1 for item in group_items if item.ai_suggestion == "revoke")
        reviewees.append(
            AccessReviewRevieweeGroup(
                reviewee_email=email,
                reviewee_name=first.reviewee_name,
                item_count=len(group_items),
                decided_count=decided_count,
                revoke_count=revoke_count,
                escalate_count=escalate_count,
                suggested_revoke_count=suggested_revoke_count,
                items=[item_response(item) for item in group_items],
            )
        )

    summary = assignment_summary(db, assignment)
    return AccessReviewAssignmentDetail(
        **summary.model_dump(),
        campaign=campaign_summary(db, campaign),
        reviewees=reviewees,
    )


def submit_decisions(
    db: Session,
    assignment: AccessReviewAssignment,
    decisions: list[tuple[UUID, str, str | None]],
) -> tuple[AccessReviewAssignmentDetail, int]:
    item_ids = [item_id for item_id, _, _ in decisions]
    items = (
        db.query(AccessReviewItem)
        .filter(AccessReviewItem.assignment_id == assignment.id, AccessReviewItem.id.in_(item_ids))
        .all()
    )
    items_by_id = {item.id: item for item in items}
    now = _now()
    updated_count = 0

    for item_id, decision, note in decisions:
        if decision not in DECISION_VALUES:
            raise HTTPException(status_code=400, detail=f"Unsupported decision: {decision}")
        item = items_by_id.get(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail=f"Review item not found: {item_id}")
        item.decision = decision
        item.decision_note = note
        item.decided_at = now
        item.updated_at = now
        updated_count += 1

    all_assignment_items = db.query(AccessReviewItem).filter(AccessReviewItem.assignment_id == assignment.id).all()
    pending_after_update = sum(1 for item in all_assignment_items if not item.decision)
    assignment.status = "submitted" if pending_after_update == 0 else "in_progress"
    assignment.submitted_at = now if assignment.status == "submitted" else None
    assignment.updated_at = now

    db.commit()
    db.refresh(assignment)
    return assignment_detail(db, assignment), updated_count


def send_reminder(db: Session, assignment: AccessReviewAssignment, actor: AccessReviewActor) -> AccessReviewAssignmentSummary:
    require_admin(actor)
    assignment.reminder_count += 1
    assignment.last_reminded_at = _now()
    assignment.updated_at = _now()
    db.commit()
    db.refresh(assignment)
    return assignment_summary(db, assignment)


def execute_revokes(db: Session, campaign: AccessReviewCampaign, actor: AccessReviewActor) -> tuple[AccessReviewCampaignDetail, list[str]]:
    require_admin(actor)
    items = (
        db.query(AccessReviewItem)
        .filter(
            AccessReviewItem.campaign_id == campaign.id,
            AccessReviewItem.decision == "revoke",
            AccessReviewItem.revoke_case_number.is_(None),
        )
        .order_by(AccessReviewItem.reviewee_name.asc())
        .all()
    )
    created_cases: list[str] = []
    now = _now()
    for item in items:
        request = crud.create_access_request(
            db,
            {
                "request_type": "remove_access",
                "status": "pending",
                "employee_email": item.reviewee_email,
                "employee_name": item.reviewee_name,
                "application": item.application,
                "permission_level": item.permission_level or "Assigned access",
                "duration_type": "permanent",
                "business_justification": (
                    f"Access review campaign '{campaign.name}' recommended revocation. "
                    f"Reviewer decision note: {item.decision_note or 'No note provided.'}"
                ),
                "requested_by_email": actor.email,
                "requested_by_name": actor.name,
                "priority": "medium",
                "assigned_to_email": item.reviewee_email,
                "assigned_to_name": item.reviewee_name,
            },
        )
        item.revoke_case_number = request.case_number
        item.revoke_executed_at = now
        item.updated_at = now
        created_cases.append(request.case_number)
        crud.create_audit_log(
            db,
            {
                "actor_email": actor.email,
                "actor_name": actor.name,
                "action": "access_review_revoke_case_created",
                "resource": request.case_number,
                "details": f"Revoke case created from campaign {campaign.name} for {item.application}",
                "status": "pending",
            },
        )

    db.flush()
    counts = _campaign_counts(db, campaign.id)
    if campaign.status != "completed" and counts["item_count"] > 0 and counts["pending_revoke_count"] == 0:
        campaign.status = "completed"
        campaign.completed_at = now
    campaign.updated_at = now
    db.commit()
    db.refresh(campaign)
    return campaign_detail(db, campaign), created_cases


def delete_draft_campaign(db: Session, campaign: AccessReviewCampaign, actor: AccessReviewActor) -> None:
    require_admin(actor)
    if campaign.status != "draft":
        raise HTTPException(status_code=400, detail="Only draft access review campaigns can be deleted.")
    db.delete(campaign)
    db.commit()


def seed_demo_campaign(db: Session, actor: AccessReviewActor) -> AccessReviewCampaign:
    if not settings.demo_mode:
        raise HTTPException(status_code=403, detail="Access review demo data is only available when DEMO_MODE=true.")

    existing = (
        db.query(AccessReviewCampaign)
        .filter(AccessReviewCampaign.name == "Q2 2026 Access Recertification")
        .first()
    )
    if existing is not None:
        return existing

    now = _now()
    campaign = AccessReviewCampaign(
        name="Q2 2026 Access Recertification",
        scope_type="all",
        status="active",
        due_date=now + timedelta(days=10),
        created_by_email=actor.email,
        created_by_name=actor.name,
        launched_at=now,
    )
    db.add(campaign)
    db.flush()

    assignment = AccessReviewAssignment(
        campaign_id=campaign.id,
        reviewer_email=actor.email,
        reviewer_name=actor.name,
        status="in_progress",
        due_at=campaign.due_date,
        reminder_count=1,
        last_reminded_at=now - timedelta(days=1),
    )
    db.add(assignment)
    db.flush()

    demo_rows = [
        ("Nazish.Baliyan@example.com", "Nazish Baliyan", "Zoom-Prod", "Assigned License", "revoke", "Duplicate Zoom access appears review-worthy.", "revoke"),
        ("Nazish.Baliyan@example.com", "Nazish Baliyan", "Jira Cloud", "App Role Assignment", "keep", "Project tooling aligns with active research workflows.", "keep"),
        ("Nazish.Baliyan@example.com", "Nazish Baliyan", "Global Admin Lab", "Privileged", "escalate", "Privileged lab access needs secondary approval.", None),
        ("Kapil.Kavitha@example.com", "Kapil Rajesh Kavitha", "CampusNexus Cloud SSO", "Group Membership", "keep", "Student-system access has no stale signal.", None),
        ("Kapil.Kavitha@example.com", "Kapil Rajesh Kavitha", "Slack-Production", "Direct Group", "keep", "Collaboration access is common for this profile.", None),
        ("Swapnil.Mane@example.com", "Swapnil Shankar Mane", "Oracle eService Integration", "App Role Assignment", "escalate", "Integration access is sensitive and should be manually checked.", None),
    ]
    for email, name, app, level, suggestion, reason, decision in demo_rows:
        db.add(
            AccessReviewItem(
                campaign_id=campaign.id,
                assignment_id=assignment.id,
                reviewee_email=email,
                reviewee_name=name,
                application=app,
                permission_level=level,
                ai_suggestion=suggestion,
                ai_reason=reason,
                decision=decision,
                decision_note="Seeded reviewer decision." if decision else None,
                decided_at=now - timedelta(hours=6) if decision else None,
            )
        )

    db.commit()
    db.refresh(campaign)
    return campaign
