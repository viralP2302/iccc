from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app import graph_client
from app.config import settings
from app.database import get_db
from app.schemas.app_review import (
    AppCatalogRefreshResponse,
    AppCatalogResponse,
    AppReviewAppDetail,
    AppReviewCampaignCreate,
    AppReviewCampaignDetail,
    AppReviewCampaignStatus,
    AppReviewCampaignSummary,
    AppReviewDecisionSubmit,
    AppReviewDecisionSubmitResponse,
    AppReviewDeleteResponse,
    AppReviewExecuteResponse,
    AppReviewGroupMember,
    AppReviewGroupMembersResponse,
    AppReviewMemberDecisionRequest,
    AppReviewMemberDecisionResponse,
    AppReviewPermissionsResponse,
    AppReviewRemoveAppResponse,
    AppReviewUsageResponse,
    AppReviewUserActivityResponse,
    CatalogApp,
    ReviewScheduleCreate,
    ReviewScheduleDeleteResponse,
    ReviewScheduleDetail,
    ReviewScheduleRunNowResponse,
    ReviewScheduleRunResponse,
    ReviewScheduleSummary,
    ReviewScheduleTestNotifyResponse,
    ReviewScheduleUpdate,
)
from app import scheduler
from app.services import app_review_service as service
from app.services import review_schedule_service as schedule_service
from app.services.app_review_service import AccessReviewActor

router = APIRouter(prefix="/app-reviews", tags=["app-reviews"])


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


@router.get("/probe")
def probe_app_review(
    sample_size: int = Query(2, ge=1, le=5),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    """Phase 0 read-only feasibility probe.

    Confirms our registered Azure app can read the data Application Review needs
    (service principals, owners, app role assignments, group members) and reports
    per-call status plus the Graph permission each maps to. No DB writes."""
    try:
        return graph_client.probe_app_review_access(sample_size=sample_size)
    except Exception as exc:  # pragma: no cover - external integration safety
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/census")
def app_census(actor: AccessReviewActor = Depends(current_demo_actor)):
    """One-shot authoritative count of tenant apps (Graph /$count) to validate the data."""
    service.require_admin(actor)
    try:
        return graph_client.tenant_app_census()
    except Exception as exc:  # pragma: no cover - external integration safety
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/campaigns", response_model=AppReviewCampaignSummary, status_code=201)
def create_campaign(
    body: AppReviewCampaignCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    campaign = service.create_campaign(db, body.name, body.app_scope, body.due_date, actor)
    # Snapshot fetch from Graph happens in the background; UI polls the status endpoint.
    background_tasks.add_task(service.run_snapshot_build, campaign.id)
    return service.campaign_summary(db, campaign)


# --------------------------------------------------------------------------- #
# App catalog (cached picklist for scheduled reviews)
# --------------------------------------------------------------------------- #
@router.get("/catalog", response_model=AppCatalogResponse)
def get_catalog(
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    apps, synced_at = service.list_catalog(db)
    return AppCatalogResponse(
        synced_at=synced_at,
        count=len(apps),
        apps=[
            CatalogApp(
                sp_object_id=a.sp_object_id,
                app_id=a.app_id,
                display_name=a.display_name,
                sso_type=a.sso_type,
                app_source=a.app_source,
                account_enabled=a.account_enabled,
            )
            for a in apps
        ],
    )


@router.post("/catalog/refresh", response_model=AppCatalogRefreshResponse, status_code=202)
def refresh_catalog(
    background_tasks: BackgroundTasks,
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    background_tasks.add_task(service.refresh_catalog, actor.email)
    return AppCatalogRefreshResponse(status="refreshing")


# --------------------------------------------------------------------------- #
# Review schedules
# --------------------------------------------------------------------------- #
def _run_response(run) -> ReviewScheduleRunResponse | None:
    if run is None:
        return None
    return ReviewScheduleRunResponse(
        id=run.id,
        campaign_id=run.campaign_id,
        trigger_type=run.trigger_type,
        triggered_at=run.triggered_at,
        status=run.status,
        safe_count=run.safe_count,
        flag_count=run.flag_count,
        manual_count=run.manual_count,
        error=run.error,
    )


def _schedule_summary(db: Session, schedule) -> ReviewScheduleSummary:
    run_count, completed_run_count = schedule_service.run_counts(db, schedule.id)
    return ReviewScheduleSummary(
        id=schedule.id,
        name=schedule.name,
        owner_email=schedule.owner_email,
        owner_name=schedule.owner_name,
        cadence=schedule.cadence,
        start_date=schedule.start_date,
        next_run_at=schedule.next_run_at,
        last_run_at=schedule.last_run_at,
        status=schedule.status,
        app_count=schedule_service.app_count(db, schedule.id),
        run_count=run_count,
        completed_run_count=completed_run_count,
        created_by_email=schedule.created_by_email,
        created_by_name=schedule.created_by_name,
        created_at=schedule.created_at,
        latest_run=_run_response(schedule_service.latest_run(db, schedule.id)),
    )


def _schedule_detail(db: Session, schedule) -> ReviewScheduleDetail:
    summary = _schedule_summary(db, schedule)
    apps = schedule_service.schedule_apps(db, schedule.id)
    runs = schedule_service.schedule_runs(db, schedule.id)
    return ReviewScheduleDetail(
        **summary.model_dump(),
        apps=[
            {"sp_object_id": a.sp_object_id, "app_id": a.app_id, "display_name": a.display_name}
            for a in apps
        ],
        runs=[_run_response(r) for r in runs],
    )


@router.get("/schedules", response_model=list[ReviewScheduleSummary])
def list_schedules(
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    return [_schedule_summary(db, s) for s in schedule_service.list_schedules(db)]


@router.post("/schedules", response_model=ReviewScheduleDetail, status_code=201)
def create_schedule(
    body: ReviewScheduleCreate,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    schedule = schedule_service.create_schedule(
        db,
        name=body.name,
        owner_email=body.owner_email,
        owner_name=body.owner_name,
        cadence=body.cadence,
        start_date=body.start_date,
        apps=[a.model_dump() for a in body.apps],
        actor=actor,
    )
    scheduler.sync_schedule_jobs(str(schedule.id))
    return _schedule_detail(db, schedule)


@router.get("/schedules/{schedule_id}", response_model=ReviewScheduleDetail)
def get_schedule(
    schedule_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    schedule = schedule_service.get_schedule_or_404(db, schedule_id)
    return _schedule_detail(db, schedule)


@router.patch("/schedules/{schedule_id}", response_model=ReviewScheduleDetail)
def update_schedule(
    schedule_id: UUID,
    body: ReviewScheduleUpdate,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    schedule = schedule_service.get_schedule_or_404(db, schedule_id)
    schedule = schedule_service.update_schedule(
        db, schedule, actor, name=body.name, status=body.status, cadence=body.cadence
    )
    scheduler.sync_schedule_jobs(str(schedule.id))
    return _schedule_detail(db, schedule)


@router.delete("/schedules/{schedule_id}", response_model=ReviewScheduleDeleteResponse)
def delete_schedule(
    schedule_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    schedule = schedule_service.get_schedule_or_404(db, schedule_id)
    deleted_id = schedule_service.delete_schedule(db, schedule, actor)
    scheduler.remove_schedule_jobs(str(deleted_id))
    return ReviewScheduleDeleteResponse(ok=True, deleted_id=deleted_id)


@router.post("/schedules/{schedule_id}/run-now", response_model=ReviewScheduleRunNowResponse, status_code=202)
def run_schedule_now(
    schedule_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    schedule = schedule_service.get_schedule_or_404(db, schedule_id)
    run = schedule_service.start_run(db, schedule, "manual")
    # Execute then re-sync triggers: a manual run on an overdue schedule advances
    # next_run_at, which must re-arm the next occurrence and clear "Overdue".
    background_tasks.add_task(scheduler.run_manual_review_job, run.id, str(schedule_id))
    return ReviewScheduleRunNowResponse(run=_run_response(run))


@router.post("/schedules/{schedule_id}/test-notification", response_model=ReviewScheduleTestNotifyResponse)
def send_schedule_test_notification(
    schedule_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    """Send a mock highlights notification to the owner (Teams + Outlook) to verify delivery."""
    schedule = schedule_service.get_schedule_or_404(db, schedule_id)
    results = schedule_service.send_test_notification(db, schedule, actor)
    return ReviewScheduleTestNotifyResponse(
        owner_email=schedule.owner_email,
        teams=results["teams"],
        email=results["email"],
    )


@router.get("/campaigns", response_model=list[AppReviewCampaignSummary])
def list_campaigns(
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    return service.list_campaigns(db)


@router.get("/campaigns/{campaign_id}", response_model=AppReviewCampaignDetail)
def get_campaign(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    campaign = service.get_campaign_or_404(db, campaign_id)
    return service.campaign_detail(db, campaign)


def _slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", value or "").strip("_").lower()
    return slug or "review"


def _format_owners(app) -> str:
    parts: list[str] = []
    for owner in app.owners_json or []:
        if not isinstance(owner, dict):
            continue
        name = owner.get("display_name") or owner.get("email")
        if not name:
            continue
        email = owner.get("email")
        parts.append(f"{name} <{email}>" if email and email != name else str(name))
    return "; ".join(parts) or "No owner resolved"


@router.get("/campaigns/{campaign_id}/export")
def export_campaign_results(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    """Download a completed review run's per-app results as CSV.

    One row per application in the campaign: owner, auto-classification, risk
    level, assignment counts and review progress - a portable report to keep
    alongside the interactive campaign view."""
    service.require_admin(actor)
    campaign = service.get_campaign_or_404(db, campaign_id)

    from app.models import AppReviewApp

    apps = (
        db.query(AppReviewApp)
        .filter(AppReviewApp.campaign_id == campaign_id)
        .order_by(AppReviewApp.classification.asc(), AppReviewApp.display_name.asc())
        .all()
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "Application",
            "App source",
            "SSO type",
            "Classification",
            "Risk level",
            "Owner(s)",
            "Direct users",
            "Groups",
            "Decisions recorded",
            "App status",
            "Removal case",
        ]
    )
    for app in apps:
        writer.writerow(
            [
                app.display_name or "",
                app.app_source or "",
                app.sso_type or "",
                (app.classification or "unclassified").capitalize(),
                (app.risk_level or "none").capitalize(),
                _format_owners(app),
                app.direct_user_count or 0,
                app.group_count or 0,
                app.decided_count or 0,
                app.status or "",
                app.removal_case_number or "",
            ]
        )

    buffer.seek(0)
    stamp = (campaign.snapshot_completed_at or campaign.created_at or datetime.utcnow()).strftime("%Y%m%d")
    filename = f"app_review_{_slug(campaign.name)}_{stamp}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/campaigns/{campaign_id}/status", response_model=AppReviewCampaignStatus)
def get_campaign_status(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    campaign = service.get_campaign_or_404(db, campaign_id)
    return AppReviewCampaignStatus(
        id=campaign.id,
        status=campaign.status,
        app_count=campaign.app_count,
        snapshot_started_at=campaign.snapshot_started_at,
        snapshot_completed_at=campaign.snapshot_completed_at,
        snapshot_error=campaign.snapshot_error,
        built=campaign.status in {"active", "completed"},
    )


@router.get("/campaigns/{campaign_id}/apps/{app_id}", response_model=AppReviewAppDetail)
def get_app(
    campaign_id: UUID,
    app_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    service.require_admin(actor)
    service.get_campaign_or_404(db, campaign_id)
    app = service.get_app_or_404(db, campaign_id, app_id)
    return service.app_detail(db, app)


@router.get("/campaigns/{campaign_id}/apps/{app_id}/usage", response_model=AppReviewUsageResponse)
def get_app_usage(
    campaign_id: UUID,
    app_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    """Last sign-in per user for this app, loaded lazily from the sign-in logs."""
    service.require_admin(actor)
    service.get_campaign_or_404(db, campaign_id)
    app = service.get_app_or_404(db, campaign_id, app_id)
    result = graph_client.get_app_user_signins(app.app_id or "")
    return AppReviewUsageResponse(
        app_id=app.id,
        status=result.get("status", "failed"),
        error=result.get("error"),
        last_by_user=result.get("last_by_user", {}),
    )


@router.get(
    "/campaigns/{campaign_id}/apps/{app_id}/users/{principal_id}/activity",
    response_model=AppReviewUserActivityResponse,
)
def get_user_activity(
    campaign_id: UUID,
    app_id: UUID,
    principal_id: str,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    """Deep per-user activity drill-down: overall + app sign-ins, directory roles, PIM eligibility."""
    service.require_admin(actor)
    service.get_campaign_or_404(db, campaign_id)
    app = service.get_app_or_404(db, campaign_id, app_id)
    result = graph_client.get_user_activity(principal_id, app.app_id or None)
    return AppReviewUserActivityResponse(**result)


@router.get("/campaigns/{campaign_id}/apps/{app_id}/permissions", response_model=AppReviewPermissionsResponse)
def get_app_permissions(
    campaign_id: UUID,
    app_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    """API permissions (OAuth2 delegated scopes + application permissions) this app holds."""
    service.require_admin(actor)
    service.get_campaign_or_404(db, campaign_id)
    app = service.get_app_or_404(db, campaign_id, app_id)
    result = graph_client.get_app_permissions(app.sp_object_id or "")
    return AppReviewPermissionsResponse(
        app_id=app.id,
        status=result.get("status", "failed"),
        error=result.get("error"),
        delegated_scopes=result.get("delegated_scopes", []),
        app_permissions=result.get("app_permissions", []),
    )


@router.post("/campaigns/{campaign_id}/apps/{app_id}/remove", response_model=AppReviewRemoveAppResponse)
def remove_app(
    campaign_id: UUID,
    app_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    """Flag an entire app for removal (creates a remove_access remediation case)."""
    campaign = service.get_campaign_or_404(db, campaign_id)
    app = service.get_app_or_404(db, campaign_id, app_id)
    summary, case_number = service.flag_app_removal(db, campaign, app, actor)
    return AppReviewRemoveAppResponse(app=summary, case_number=case_number)


@router.get(
    "/campaigns/{campaign_id}/items/{item_id}/members",
    response_model=AppReviewGroupMembersResponse,
)
def get_group_members(
    campaign_id: UUID,
    item_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    """Expand a group assignment's members live from Graph (read-only)."""
    service.require_admin(actor)
    service.get_campaign_or_404(db, campaign_id)
    from app.models import AppReviewItem

    item = (
        db.query(AppReviewItem)
        .filter(AppReviewItem.id == item_id, AppReviewItem.campaign_id == campaign_id)
        .first()
    )
    if item is None or item.access_type != "group_assignment":
        raise HTTPException(status_code=404, detail="Group assignment not found in this campaign")
    result = graph_client.get_group_members(str(item.principal_id), limit=200)
    decisions = service.member_decisions_for_group(db, item.id)
    members = []
    for m in result.get("members", []):
        dec = decisions.get(m.get("id"))
        members.append(
            AppReviewGroupMember(
                id=m.get("id"),
                display_name=m.get("display_name"),
                email=m.get("email"),
                decision=dec.decision if dec else None,
                decision_note=dec.decision_note if dec else None,
                remediation_case_number=dec.remediation_case_number if dec else None,
                approver_email=dec.approver_email if dec else None,
                approver_name=dec.approver_name if dec else None,
                decided_by_email=dec.decided_by_email if dec else None,
                decided_at=dec.decided_at if dec else None,
            )
        )
    return AppReviewGroupMembersResponse(
        item_id=item.id,
        group=item.principal_display_name,
        status=result.get("status", "failed"),
        error=result.get("error"),
        count=result.get("count", 0),
        members=members,
    )


@router.post(
    "/campaigns/{campaign_id}/items/{item_id}/members/decision",
    response_model=AppReviewMemberDecisionResponse,
)
def submit_member_decision(
    campaign_id: UUID,
    item_id: UUID,
    body: AppReviewMemberDecisionRequest,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    """Persist a decision (approve / make_direct / remove) on one group member.

    make_direct/remove immediately create a remediation case (read-only Graph posture)."""
    service.require_admin(actor)
    campaign = service.get_campaign_or_404(db, campaign_id)
    from app.models import AppReviewItem

    group_item = (
        db.query(AppReviewItem)
        .filter(AppReviewItem.id == item_id, AppReviewItem.campaign_id == campaign_id)
        .first()
    )
    if group_item is None or group_item.access_type != "group_assignment":
        raise HTTPException(status_code=404, detail="Group assignment not found in this campaign")
    row = service.submit_member_decision(
        db,
        campaign,
        group_item,
        {"id": body.member_id, "display_name": body.member_display_name, "email": body.member_email},
        body.decision,
        body.note,
        actor,
        approver_email=body.approver_email,
        approver_name=body.approver_name,
    )
    return AppReviewMemberDecisionResponse(
        member_id=row.member_id,
        decision=row.decision,
        decision_note=row.decision_note,
        remediation_case_number=row.remediation_case_number,
        approver_email=row.approver_email,
        approver_name=row.approver_name,
        decided_by_email=row.decided_by_email,
        decided_at=row.decided_at,
    )


@router.post("/campaigns/{campaign_id}/decisions", response_model=AppReviewDecisionSubmitResponse)
def submit_decisions(
    campaign_id: UUID,
    body: AppReviewDecisionSubmit,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    campaign = service.get_campaign_or_404(db, campaign_id)
    summary, updated_count = service.submit_decisions(
        db,
        campaign,
        [
            (d.item_id, d.decision, d.note, d.move_target_group, d.approver_email, d.approver_name)
            for d in body.decisions
        ],
        actor,
    )
    return AppReviewDecisionSubmitResponse(campaign=summary, updated_count=updated_count)


@router.post("/campaigns/{campaign_id}/execute", response_model=AppReviewExecuteResponse)
def execute_remediations(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    campaign = service.get_campaign_or_404(db, campaign_id)
    detail, created_cases = service.execute_remediations(db, campaign, actor)
    return AppReviewExecuteResponse(campaign=detail, created_cases=created_cases)


@router.delete("/campaigns/{campaign_id}", response_model=AppReviewDeleteResponse)
def delete_campaign(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    actor: AccessReviewActor = Depends(current_demo_actor),
):
    campaign = service.get_campaign_or_404(db, campaign_id)
    deleted_id = service.delete_campaign(db, campaign, actor)
    return AppReviewDeleteResponse(ok=True, deleted_id=deleted_id)
