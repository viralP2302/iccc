from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas.access_review import (
    AccessReviewCampaignCreate,
    AccessReviewCampaignDetail,
    AccessReviewCampaignSummary,
    AccessReviewDecisionSubmit,
    AccessReviewDecisionSubmitResponse,
    AccessReviewDeleteResponse,
    AccessReviewExecuteResponse,
    AccessReviewReminderResponse,
    AccessReviewSeedResponse,
    AccessReviewAssignmentDetail,
    AccessReviewAssignmentSummary,
)
from app.services import access_review_service as service
from app.services.access_review_service import AccessReviewActor

router = APIRouter(prefix="/access-reviews", tags=["access-reviews"])


def _name_from_email(email: str) -> str:
    local = email.split("@", 1)[0]
    return " ".join(part.capitalize() for part in local.replace("-", ".").replace("_", ".").split(".") if part) or email


def current_demo_actor(
    x_user_email: str | None = Header(default=None, alias="X-User-Email"),
    x_user_role: str | None = Header(default=None, alias="X-User-Role"),
) -> AccessReviewActor:
    # Temporary until Entra SSO session is enforced.
    email = (x_user_email or settings.default_operator_email or "").strip()
    if not email:
        raise HTTPException(status_code=400, detail="Operator email is not configured. Set DEFAULT_OPERATOR_EMAIL until SSO is enabled.")
    role = (x_user_role or "it_admin").strip()
    return AccessReviewActor(email=email, name=_name_from_email(email), role=role)


@router.post("/campaigns", response_model=AccessReviewCampaignDetail, status_code=201)
def create_campaign(
    body: AccessReviewCampaignCreate,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    return service.create_campaign(db, body, actor)


@router.get("/campaigns", response_model=list[AccessReviewCampaignSummary])
def list_campaigns(
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    return service.list_campaigns(db)


@router.get("/campaigns/{campaign_id}", response_model=AccessReviewCampaignDetail)
def get_campaign(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    campaign = service.get_campaign_or_404(db, campaign_id)
    return service.campaign_detail(db, campaign)


@router.post("/campaigns/{campaign_id}/execute", response_model=AccessReviewExecuteResponse)
def execute_campaign_revokes(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    campaign = service.get_campaign_or_404(db, campaign_id)
    detail, created_cases = service.execute_revokes(db, campaign, actor)
    return AccessReviewExecuteResponse(campaign=detail, created_cases=created_cases)


@router.delete("/campaigns/{campaign_id}", response_model=AccessReviewDeleteResponse)
def delete_campaign(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    campaign = service.get_campaign_or_404(db, campaign_id)
    service.delete_draft_campaign(db, campaign, actor)
    return AccessReviewDeleteResponse(ok=True, deleted_id=campaign_id)


@router.get("/my-reviews", response_model=list[AccessReviewAssignmentSummary])
def my_reviews(
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    return service.list_my_reviews(db, actor)


@router.get("/assignments/{assignment_id}", response_model=AccessReviewAssignmentDetail)
def get_assignment(
    assignment_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    assignment = service.get_assignment_or_404(db, assignment_id)
    service.ensure_assignment_access(assignment, actor)
    return service.assignment_detail(db, assignment)


@router.post("/assignments/{assignment_id}/decisions", response_model=AccessReviewDecisionSubmitResponse)
def submit_assignment_decisions(
    assignment_id: UUID,
    body: AccessReviewDecisionSubmit,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    assignment = service.get_assignment_or_404(db, assignment_id)
    service.ensure_assignment_access(assignment, actor)
    detail, updated_count = service.submit_decisions(
        db,
        assignment,
        [(item.item_id, item.decision, item.note) for item in body.decisions],
    )
    return AccessReviewDecisionSubmitResponse(assignment=detail, updated_count=updated_count)


@router.post("/assignments/{assignment_id}/remind", response_model=AccessReviewReminderResponse)
def remind_assignment(
    assignment_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    assignment = service.get_assignment_or_404(db, assignment_id)
    summary = service.send_reminder(db, assignment, actor)
    return AccessReviewReminderResponse(
        assignment=summary,
        delivered=False,
        message="Reminder recorded. Teams/email delivery will be wired after notification policy is finalized.",
    )


@router.post("/demo/seed", response_model=AccessReviewSeedResponse)
def seed_demo_data(
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    if not settings.demo_mode:
        raise HTTPException(status_code=403, detail="Demo seed is only available when DEMO_MODE=true.")
    service.require_admin(actor)
    campaign = service.seed_demo_campaign(db, actor)
    return AccessReviewSeedResponse(ok=True, campaign_id=campaign.id, message="Access review demo data is ready.")
