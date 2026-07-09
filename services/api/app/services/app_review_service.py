from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import crud, graph_client
from app.database import SessionLocal
from app.models import (
    AppCatalogApp,
    AppReviewApp,
    AppReviewCampaign,
    AppReviewGroupMemberDecision,
    AppReviewItem,
)
from app.schemas.app_review import (
    AppReviewAppDetail,
    AppReviewAppSummary,
    AppReviewCampaignDetail,
    AppReviewCampaignSummary,
    AppReviewItemResponse,
    AppReviewOwner,
)
from app.services import security_rules_service
from app.services.security_rules_service import AppSignals

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AccessReviewActor:
    """Operator performing an application review (temporary until SSO is enforced)."""

    email: str
    name: str
    role: str


ADMIN_ROLES = {"it_admin", "application_admin", "security_admin", "admin"}


def is_admin(actor: AccessReviewActor) -> bool:
    return actor.role.lower() in ADMIN_ROLES


def require_admin(actor: AccessReviewActor) -> None:
    if not is_admin(actor):
        raise HTTPException(status_code=403, detail="Application review administration requires an admin role.")

DECISION_VALUES = {"approve", "reject", "move_group"}
REMEDIATION_DECISIONS = {"reject", "move_group"}
# Decisions available on an individual group member (expanded from a group assignment).
MEMBER_DECISION_VALUES = {"approve", "make_direct", "remove"}
MEMBER_REMEDIATION_DECISIONS = {"make_direct", "remove"}
# Monthly security-team cadence: keep one snapshot bounded so a campaign build
# stays predictable. These are generous for a single-tenant enterprise estate.
SNAPSHOT_APP_LIMIT = 1500
MAX_DIRECT_USERS_PER_APP = 500
MAX_GROUPS_PER_APP = 200


def _now() -> datetime:
    return datetime.utcnow()


def _approver_suffix(email: str | None, name: str | None) -> str:
    """Human-readable 'Approved by ...' suffix for case justifications / audit details."""
    email = (email or "").strip()
    name = (name or "").strip()
    if not email and not name:
        return ""
    who = f"{name} ({email})" if name and email else (name or email)
    return f" Approved by {who}."


# --------------------------------------------------------------------------- #
# Snapshot build (runs in a background task with its own DB session)
# --------------------------------------------------------------------------- #
def run_snapshot_build(campaign_id: UUID, apps: list[dict] | None = None) -> None:
    """Populate a campaign with apps + owners + assignments from Microsoft Graph.

    Designed to run in a FastAPI BackgroundTask, so it owns its own session and
    swallows/records errors onto the campaign row instead of raising.

    If ``apps`` is provided (e.g. the selected apps of a scheduled review), only
    those apps are snapshotted; otherwise the whole tenant scope is listed."""
    db = SessionLocal()
    try:
        campaign = db.get(AppReviewCampaign, campaign_id)
        if campaign is None:
            return
        campaign.status = "building"
        campaign.snapshot_started_at = _now()
        campaign.snapshot_error = None
        db.commit()

        if apps is None:
            apps = graph_client.list_enterprise_apps(scope=campaign.app_scope, limit=SNAPSHOT_APP_LIMIT)
        # Load the security checklist once; every app is classified against it.
        rules = security_rules_service.load_rules(db)
        email_cache: dict[str, str | None] = {}
        # One tenant-wide pass to find principals (users + groups) eligible for / assigned a
        # privileged directory role, so we can flag high-blast-radius access per assignment
        # without a Graph call per user. Empty set if PIM/role data isn't reachable.
        privileged_ids = graph_client.get_privileged_principal_ids()
        app_count = 0

        for app in apps:
            sp_id = app.get("sp_object_id")
            if not sp_id:
                continue
            owners = graph_client.get_app_owners(sp_id)
            assignments = graph_client.get_app_assignments(sp_id, app.get("app_roles"))
            direct_users = assignments.get("users", [])[:MAX_DIRECT_USERS_PER_APP]
            groups = assignments.get("groups", [])[:MAX_GROUPS_PER_APP]

            # Bulk-resolve emails for this app's direct users in one Graph call instead of
            # one lookup per user (the N+1 that made heavy apps appear stuck).
            unresolved_ids = [
                uid for u in direct_users if (uid := u.get("principal_id")) and uid not in email_cache
            ]
            if unresolved_ids:
                resolved = graph_client.resolve_user_emails_bulk(unresolved_ids)
                for uid in unresolved_ids:
                    email_cache[uid] = resolved.get(uid)

            sso_type = app.get("sso_type") or "none"
            account_enabled = app.get("account_enabled")
            app_source = app.get("app_source") or "internal"
            risk_flags, risk_level = _compute_risk(
                owner_resolved=bool(owners),
                account_enabled=account_enabled,
                sso_type=sso_type,
                direct_users=direct_users,
                groups=groups,
                app_source=app_source,
            )
            # Auto-classify against the editable security checklist (safe/flag/manual).
            signals = AppSignals(
                owner_resolved=bool(owners),
                account_enabled=account_enabled,
                sso_type=sso_type,
                is_microsoft=app_source == "microsoft",
                has_privileged_direct=any(
                    role_tier(u.get("app_role_name")) == "privileged" for u in direct_users
                ),
                direct_user_count=len(direct_users),
                has_access=bool(direct_users or groups),
            )
            classification, classification_reasons = security_rules_service.classify_app(signals, rules)

            app_row = AppReviewApp(
                campaign_id=campaign.id,
                sp_object_id=sp_id,
                app_id=app.get("app_id"),
                display_name=app.get("display_name") or "Unknown application",
                sso_mode=app.get("sso_mode"),
                sso_type=sso_type,
                app_source=app.get("app_source") or "internal",
                account_enabled=account_enabled,
                owners_json=owners or [],
                owner_resolved=bool(owners),
                direct_user_count=len(direct_users),
                group_count=len(groups),
                risk_flags=risk_flags,
                risk_level=risk_level,
                classification=classification,
                classification_reasons=classification_reasons,
                status="pending",
            )
            db.add(app_row)
            db.flush()

            for user in direct_users:
                principal_id = user.get("principal_id")
                email = _resolve_email(principal_id, email_cache)
                db.add(
                    AppReviewItem(
                        campaign_id=campaign.id,
                        app_review_app_id=app_row.id,
                        principal_type="user",
                        principal_id=principal_id,
                        principal_display_name=user.get("principal_display_name") or "Unknown user",
                        principal_email=email,
                        app_role_id=user.get("app_role_id"),
                        app_role_name=user.get("app_role_name"),
                        access_type="direct_user",
                        assignment_id=user.get("assignment_id"),
                        privileged_pim=bool(principal_id and principal_id in privileged_ids),
                    )
                )

            for group in groups:
                member_count = graph_client.get_group_member_count(group.get("principal_id"))
                db.add(
                    AppReviewItem(
                        campaign_id=campaign.id,
                        app_review_app_id=app_row.id,
                        principal_type="group",
                        principal_id=group.get("principal_id"),
                        principal_display_name=group.get("principal_display_name") or "Unknown group",
                        principal_email=None,
                        app_role_id=group.get("app_role_id"),
                        app_role_name=group.get("app_role_name"),
                        access_type="group_assignment",
                        assignment_id=group.get("assignment_id"),
                        group_member_count=member_count,
                        privileged_pim=bool(group.get("principal_id") and group.get("principal_id") in privileged_ids),
                    )
                )

            app_count += 1
            db.commit()

        campaign = db.get(AppReviewCampaign, campaign_id)
        if campaign is not None:
            campaign.app_count = app_count
            campaign.status = "active"
            campaign.snapshot_completed_at = _now()
            campaign.updated_at = _now()
            db.commit()
    except Exception as exc:  # pragma: no cover - external integration safety
        logger.exception("App review snapshot build failed for campaign %s", campaign_id)
        db.rollback()
        campaign = db.get(AppReviewCampaign, campaign_id)
        if campaign is not None:
            campaign.status = "failed"
            campaign.snapshot_error = str(exc)[:1000]
            campaign.updated_at = _now()
            db.commit()
    finally:
        db.close()


def _resolve_email(user_id: str | None, cache: dict[str, str | None]) -> str | None:
    if not user_id:
        return None
    if user_id in cache:
        return cache[user_id]
    info = graph_client.get_directory_user(user_id)
    email = (info or {}).get("email") if info else None
    cache[user_id] = email
    return email


_PRIVILEGED_ROLE_TOKENS = ("admin", "owner", "global", "privileged", "root", "write", "manage", "contributor", "editor")


def role_tier(role_name: str | None) -> str:
    """Normalize an app-defined role name into a comparable tier across all apps.

    - "default_access": Entra's sentinel "Default Access" — the user can sign in but the
      app manages its own authorization internally, so Entra knows no granularity.
    - "privileged": elevated roles (admin/owner/global/write/manage/...).
    - "standard": any other named role (user/member/reader/etc.)."""
    r = (role_name or "").strip().lower()
    if not r or r == "default access":
        return "default_access"
    if any(token in r for token in _PRIVILEGED_ROLE_TOKENS):
        return "privileged"
    return "standard"


def _compute_risk(
    *,
    owner_resolved: bool,
    account_enabled: bool | None,
    sso_type: str,
    direct_users: list[dict],
    groups: list[dict],
    app_source: str = "internal",
) -> tuple[list[str], str]:
    """First-pass risk signals for an app. Structured so real scoring can build on it.

    Returns (flags, level) where level is high|medium|none. High-severity signals are
    disabled-app-with-access and privileged direct roles; the rest are medium.

    Microsoft first-party apps never have a local owner and are governed by Microsoft,
    so owner/SSO-hygiene flags are noise for them and are suppressed — this keeps the
    "flagged" count focused on the apps the org actually owns/governs."""
    flags: list[str] = []
    high = False
    has_access = bool(direct_users or groups)
    is_microsoft = app_source == "microsoft"

    if not owner_resolved and not is_microsoft:
        flags.append("no_owner")
    if account_enabled is False and has_access:
        flags.append("disabled_with_access")
        high = True
    if sso_type != "none" and direct_users and not is_microsoft:
        flags.append("direct_users_on_sso")
    for user in direct_users:
        if role_tier(user.get("app_role_name")) == "privileged":
            flags.append("privileged_role")
            high = True
            break

    if not flags:
        return [], "none"
    return flags, "high" if high else "medium"


# --------------------------------------------------------------------------- #
# Counts + serialization
# --------------------------------------------------------------------------- #
def _campaign_counts(db: Session, campaign_id: UUID) -> dict[str, int]:
    base = db.query(AppReviewItem).filter(AppReviewItem.campaign_id == campaign_id)
    item_count = base.count()
    decided_count = base.filter(AppReviewItem.decision.isnot(None)).count()
    reject_count = base.filter(AppReviewItem.decision == "reject").count()
    move_count = base.filter(AppReviewItem.decision == "move_group").count()
    pending_remediation_count = (
        db.query(func.count(AppReviewItem.id))
        .filter(
            AppReviewItem.campaign_id == campaign_id,
            AppReviewItem.access_type == "direct_user",
            AppReviewItem.decision.in_(tuple(REMEDIATION_DECISIONS)),
            AppReviewItem.remediation_case_number.is_(None),
        )
        .scalar()
        or 0
    )
    resolved_count = base.filter(AppReviewItem.remediation_case_number.isnot(None)).count()

    apps = db.query(AppReviewApp).filter(AppReviewApp.campaign_id == campaign_id)
    app_count = apps.count()
    enabled_app_count = apps.filter(AppReviewApp.account_enabled.isnot(False)).count()
    disabled_app_count = apps.filter(AppReviewApp.account_enabled.is_(False)).count()
    reviewed_app_count = apps.filter(AppReviewApp.status == "submitted").count()
    flagged_app_count = apps.filter(AppReviewApp.risk_level != "none").count()

    sso_rows = (
        db.query(AppReviewApp.sso_type, func.count(AppReviewApp.id))
        .filter(AppReviewApp.campaign_id == campaign_id)
        .group_by(AppReviewApp.sso_type)
        .all()
    )
    sso_type_breakdown = {(sso or "none"): int(count) for sso, count in sso_rows}

    source_rows = (
        db.query(AppReviewApp.app_source, func.count(AppReviewApp.id))
        .filter(AppReviewApp.campaign_id == campaign_id)
        .group_by(AppReviewApp.app_source)
        .all()
    )
    app_source_breakdown = {(source or "internal"): int(count) for source, count in source_rows}

    return {
        "item_count": int(item_count),
        "decided_count": int(decided_count),
        "reject_count": int(reject_count),
        "move_count": int(move_count),
        "pending_remediation_count": int(pending_remediation_count),
        "resolved_count": int(resolved_count),
        "progress_pct": int(round((decided_count / item_count) * 100)) if item_count else 0,
        "enabled_app_count": int(enabled_app_count),
        "disabled_app_count": int(disabled_app_count),
        "reviewed_app_count": int(reviewed_app_count),
        "pending_app_count": int(app_count - reviewed_app_count),
        "flagged_app_count": int(flagged_app_count),
        "sso_type_breakdown": sso_type_breakdown,
        "app_source_breakdown": app_source_breakdown,
    }


def campaign_summary(db: Session, campaign: AppReviewCampaign) -> AppReviewCampaignSummary:
    counts = _campaign_counts(db, campaign.id)
    return AppReviewCampaignSummary(
        id=campaign.id,
        name=campaign.name,
        app_scope=campaign.app_scope,
        status=campaign.status,
        created_by_email=campaign.created_by_email,
        created_by_name=campaign.created_by_name,
        due_date=campaign.due_date,
        app_count=campaign.app_count,
        snapshot_started_at=campaign.snapshot_started_at,
        snapshot_completed_at=campaign.snapshot_completed_at,
        snapshot_error=campaign.snapshot_error,
        completed_at=campaign.completed_at,
        created_at=campaign.created_at,
        updated_at=campaign.updated_at,
        **counts,
    )


def _owners(app: AppReviewApp) -> list[AppReviewOwner]:
    owners: list[AppReviewOwner] = []
    for owner in app.owners_json or []:
        name = owner.get("display_name") if isinstance(owner, dict) else None
        if not name:
            continue
        owners.append(AppReviewOwner(display_name=name, email=owner.get("email")))
    return owners


def _app_counts(db: Session, app_id: UUID) -> tuple[int, int]:
    base = db.query(AppReviewItem).filter(AppReviewItem.app_review_app_id == app_id)
    item_count = base.count()
    decided_count = base.filter(AppReviewItem.decision.isnot(None)).count()
    return item_count, decided_count


def app_summary(db: Session, app: AppReviewApp) -> AppReviewAppSummary:
    item_count, decided_count = _app_counts(db, app.id)
    return AppReviewAppSummary(
        id=app.id,
        campaign_id=app.campaign_id,
        sp_object_id=app.sp_object_id,
        app_id=app.app_id,
        display_name=app.display_name,
        sso_mode=app.sso_mode,
        sso_type=app.sso_type,
        app_source=app.app_source,
        account_enabled=app.account_enabled,
        owners=_owners(app),
        owner_resolved=app.owner_resolved,
        direct_user_count=app.direct_user_count,
        group_count=app.group_count,
        item_count=item_count,
        decided_count=decided_count,
        risk_flags=list(app.risk_flags or []),
        risk_level=app.risk_level or "none",
        classification=app.classification,
        classification_reasons=list(app.classification_reasons or []),
        status=app.status,
        progress_pct=int(round((decided_count / item_count) * 100)) if item_count else 0,
        removal_case_number=app.removal_case_number,
    )


def item_response(item: AppReviewItem) -> AppReviewItemResponse:
    resp = AppReviewItemResponse.model_validate(item, from_attributes=True)
    resp.app_role_tier = role_tier(item.app_role_name)
    return resp


def app_detail(db: Session, app: AppReviewApp) -> AppReviewAppDetail:
    campaign = db.get(AppReviewCampaign, app.campaign_id)
    items = (
        db.query(AppReviewItem)
        .filter(AppReviewItem.app_review_app_id == app.id)
        .order_by(AppReviewItem.principal_display_name.asc())
        .all()
    )
    direct_users = [item_response(i) for i in items if i.access_type == "direct_user"]
    groups = [item_response(i) for i in items if i.access_type == "group_assignment"]
    summary = app_summary(db, app)
    return AppReviewAppDetail(
        **summary.model_dump(),
        campaign=campaign_summary(db, campaign),
        direct_users=direct_users,
        groups=groups,
    )


def campaign_detail(db: Session, campaign: AppReviewCampaign) -> AppReviewCampaignDetail:
    apps = (
        db.query(AppReviewApp)
        .filter(AppReviewApp.campaign_id == campaign.id)
        .order_by(AppReviewApp.display_name.asc())
        .all()
    )
    summary = campaign_summary(db, campaign)
    return AppReviewCampaignDetail(
        **summary.model_dump(),
        apps=[app_summary(db, app) for app in apps],
    )


# --------------------------------------------------------------------------- #
# Lookups
# --------------------------------------------------------------------------- #
def get_campaign_or_404(db: Session, campaign_id: UUID) -> AppReviewCampaign:
    campaign = db.get(AppReviewCampaign, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Application review campaign not found")
    return campaign


def get_app_or_404(db: Session, campaign_id: UUID, app_id: UUID) -> AppReviewApp:
    app = (
        db.query(AppReviewApp)
        .filter(AppReviewApp.id == app_id, AppReviewApp.campaign_id == campaign_id)
        .first()
    )
    if app is None:
        raise HTTPException(status_code=404, detail="Application not found in this campaign")
    return app


def list_campaigns(db: Session) -> list[AppReviewCampaignSummary]:
    campaigns = db.query(AppReviewCampaign).order_by(AppReviewCampaign.created_at.desc()).all()
    return [campaign_summary(db, c) for c in campaigns]


# --------------------------------------------------------------------------- #
# App catalog (cached tenant-wide app inventory for the schedule picklist)
# --------------------------------------------------------------------------- #
def list_catalog(db: Session) -> tuple[list[AppCatalogApp], datetime | None]:
    """Cached apps (alphabetical) plus the freshest sync timestamp."""
    apps = db.query(AppCatalogApp).order_by(AppCatalogApp.display_name.asc()).all()
    synced_at = max((a.synced_at for a in apps), default=None)
    return apps, synced_at


def refresh_catalog(actor_email: str | None = None) -> int:
    """Upsert the app catalog from a live Graph listing. Runs in a background task.

    Returns the number of apps cached. Owns its own DB session so it can be run
    detached from a request."""
    db = SessionLocal()
    try:
        apps = graph_client.list_enterprise_apps(scope="all_applications", limit=SNAPSHOT_APP_LIMIT)
        now = _now()
        seen: set[str] = set()
        for app in apps:
            sp_id = app.get("sp_object_id")
            if not sp_id:
                continue
            seen.add(sp_id)
            row = db.query(AppCatalogApp).filter(AppCatalogApp.sp_object_id == sp_id).first()
            if row is None:
                row = AppCatalogApp(sp_object_id=sp_id)
                db.add(row)
            row.app_id = app.get("app_id")
            row.display_name = app.get("display_name") or "Unknown application"
            row.sso_mode = app.get("sso_mode")
            row.sso_type = app.get("sso_type") or "none"
            row.app_source = app.get("app_source") or "internal"
            row.account_enabled = app.get("account_enabled")
            row.synced_at = now
            row.updated_at = now
        # Drop apps that no longer exist in the tenant so the picklist stays accurate.
        if seen:
            db.query(AppCatalogApp).filter(AppCatalogApp.sp_object_id.notin_(seen)).delete(synchronize_session=False)
        db.commit()
        count = db.query(AppCatalogApp).count()
        crud.create_audit_log(
            db,
            {
                "actor_email": actor_email or "system",
                "actor_name": actor_email or "System",
                "action": "app_catalog_refreshed",
                "source": "application_review",
                "resource": "app_catalog",
                "details": f"Cached {count} enterprise apps from Microsoft Graph.",
                "status": "success",
            },
        )
        return count
    except Exception as exc:  # pragma: no cover - external integration safety
        logger.exception("App catalog refresh failed")
        db.rollback()
        raise
    finally:
        db.close()


def snapshot_apps_from_catalog(db: Session, sp_object_ids: list[str]) -> list[dict]:
    """Build the run_snapshot_build app-dict list for a set of catalog apps.

    Fetches the live app_roles per app (needed to resolve assignment role names)
    while reusing cached identity/SSO metadata from the catalog."""
    rows = db.query(AppCatalogApp).filter(AppCatalogApp.sp_object_id.in_(sp_object_ids)).all()
    apps: list[dict] = []
    for row in rows:
        app_roles = graph_client.get_app_roles(row.sp_object_id)
        apps.append(
            {
                "sp_object_id": row.sp_object_id,
                "app_id": row.app_id,
                "display_name": row.display_name,
                "sso_mode": row.sso_mode,
                "sso_type": row.sso_type or "none",
                "app_source": row.app_source or "internal",
                "account_enabled": row.account_enabled,
                "app_roles": app_roles,
            }
        )
    return apps


# --------------------------------------------------------------------------- #
# Mutations
# --------------------------------------------------------------------------- #
def create_campaign(db: Session, name: str, app_scope: str, due_date: datetime | None, actor: AccessReviewActor) -> AppReviewCampaign:
    require_admin(actor)
    if app_scope not in {"sso_enabled", "all_applications"}:
        raise HTTPException(status_code=400, detail="app_scope must be 'sso_enabled' or 'all_applications'")
    campaign = AppReviewCampaign(
        name=name,
        app_scope=app_scope,
        status="building",
        created_by_email=actor.email,
        created_by_name=actor.name,
        due_date=due_date,
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


def _refresh_app_status(db: Session, app: AppReviewApp) -> None:
    item_count, decided_count = _app_counts(db, app.id)
    app.decided_count = decided_count
    if decided_count == 0:
        app.status = "pending"
    elif decided_count >= item_count:
        app.status = "submitted"
    else:
        app.status = "in_progress"
    app.updated_at = _now()


def submit_decisions(
    db: Session,
    campaign: AppReviewCampaign,
    decisions: list[tuple[UUID, str, str | None, str | None, str | None, str | None]],
    actor: AccessReviewActor,
) -> tuple[AppReviewCampaignSummary, int]:
    require_admin(actor)
    item_ids = [d[0] for d in decisions]
    items = (
        db.query(AppReviewItem)
        .filter(AppReviewItem.campaign_id == campaign.id, AppReviewItem.id.in_(item_ids))
        .all()
    )
    items_by_id = {item.id: item for item in items}
    now = _now()
    updated_count = 0
    touched_apps: set[UUID] = set()

    for item_id, decision, note, move_target, approver_email, approver_name in decisions:
        if decision not in DECISION_VALUES:
            raise HTTPException(status_code=400, detail=f"Unsupported decision: {decision}")
        item = items_by_id.get(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail=f"Review item not found: {item_id}")
        if decision == "move_group":
            if item.access_type != "direct_user":
                raise HTTPException(status_code=400, detail="move_group is only valid for direct user assignments")
            if not (move_target or "").strip():
                raise HTTPException(status_code=400, detail="move_group requires a target group")
        # Remediation decisions must record who approved them.
        if decision in REMEDIATION_DECISIONS and not (approver_email or "").strip():
            raise HTTPException(status_code=400, detail=f"An approver is required for '{decision}'")
        item.decision = decision
        item.decision_note = note
        item.move_target_group = (move_target or "").strip() or None if decision == "move_group" else None
        if decision in REMEDIATION_DECISIONS:
            item.approver_email = (approver_email or "").strip() or None
            item.approver_name = (approver_name or "").strip() or None
        else:
            item.approver_email = None
            item.approver_name = None
        item.decided_by_email = actor.email
        item.decided_at = now
        item.updated_at = now
        touched_apps.add(item.app_review_app_id)
        updated_count += 1

    for app_id in touched_apps:
        app = db.get(AppReviewApp, app_id)
        if app is not None:
            _refresh_app_status(db, app)

    db.commit()
    db.refresh(campaign)
    return campaign_summary(db, campaign), updated_count


def flag_app_removal(
    db: Session,
    campaign: AppReviewCampaign,
    app: AppReviewApp,
    actor: AccessReviewActor,
) -> tuple[AppReviewAppSummary, str]:
    """Flag an entire app for removal (e.g. unused / no assignments) as a remove_access case.

    Read-only Graph posture: this creates a remediation case for the security team rather
    than deleting anything in Entra. Idempotent — returns the existing case if already set."""
    require_admin(actor)
    if app.removal_case_number:
        return app_summary(db, app), app.removal_case_number

    now = _now()
    owner_note = ", ".join(o.get("display_name") for o in (app.owners_json or []) if isinstance(o, dict) and o.get("display_name")) or "no owner"
    justification = (
        f"Application review '{campaign.name}': flag application '{app.display_name}' for removal / "
        f"decommission. Direct users: {app.direct_user_count}, groups: {app.group_count}. Owner: {owner_note}."
    )
    request = crud.create_access_request(
        db,
        {
            "request_type": "remove_access",
            "status": "pending",
            "employee_email": "application@review",
            "employee_name": app.display_name,
            "application": app.display_name,
            "permission_level": "Entire application",
            "duration_type": "permanent",
            "business_justification": justification,
            "requested_by_email": actor.email,
            "requested_by_name": actor.name,
            "priority": "medium",
            "assigned_to_email": actor.email,
            "assigned_to_name": actor.name,
        },
    )
    app.removal_case_number = request.case_number
    app.updated_at = now
    crud.create_audit_log(
        db,
        {
            "actor_email": actor.email,
            "actor_name": actor.name,
            "action": "app_review_app_removal_flagged",
            "source": "application_review",
            "resource": request.case_number,
            "details": f"App '{app.display_name}' flagged for removal in campaign '{campaign.name}'",
            "status": "pending",
        },
    )
    db.commit()
    db.refresh(app)
    return app_summary(db, app), request.case_number


def member_decisions_for_group(db: Session, group_item_id: UUID) -> dict[str, AppReviewGroupMemberDecision]:
    """Existing member decisions for a group assignment, keyed by member object id."""
    rows = (
        db.query(AppReviewGroupMemberDecision)
        .filter(AppReviewGroupMemberDecision.group_item_id == group_item_id)
        .all()
    )
    return {row.member_id: row for row in rows if row.member_id}


def submit_member_decision(
    db: Session,
    campaign: AppReviewCampaign,
    group_item: AppReviewItem,
    member: dict,
    decision: str,
    note: str | None,
    actor: AccessReviewActor,
    approver_email: str | None = None,
    approver_name: str | None = None,
) -> AppReviewGroupMemberDecision:
    """Persist a decision on one member of a group assignment (upsert by member).

    Read-only Graph posture: make_direct/remove create a remediation case for the security
    team rather than writing to Entra. approve records an acknowledgement (no case)."""
    require_admin(actor)
    if decision not in MEMBER_DECISION_VALUES:
        raise HTTPException(status_code=400, detail=f"Unsupported member decision: {decision}")
    member_id = (member.get("id") or "").strip()
    if not member_id:
        raise HTTPException(status_code=400, detail="member_id is required")
    # Remediation decisions must record who approved them.
    if decision in MEMBER_REMEDIATION_DECISIONS and not (approver_email or "").strip():
        raise HTTPException(status_code=400, detail=f"An approver is required for '{decision}'")

    member_name = member.get("display_name") or "Unknown user"
    member_email = member.get("email")
    now = _now()

    row = (
        db.query(AppReviewGroupMemberDecision)
        .filter(
            AppReviewGroupMemberDecision.group_item_id == group_item.id,
            AppReviewGroupMemberDecision.member_id == member_id,
        )
        .first()
    )
    if row is None:
        row = AppReviewGroupMemberDecision(
            campaign_id=campaign.id,
            app_review_app_id=group_item.app_review_app_id,
            group_item_id=group_item.id,
            member_id=member_id,
            member_display_name=member_name,
            member_email=member_email,
        )
        db.add(row)
    else:
        row.member_display_name = member_name
        row.member_email = member_email

    row.decision = decision
    row.decision_note = note
    if decision in MEMBER_REMEDIATION_DECISIONS:
        row.approver_email = (approver_email or "").strip() or None
        row.approver_name = (approver_name or "").strip() or None
    else:
        row.approver_email = None
        row.approver_name = None
    row.decided_by_email = actor.email
    row.decided_at = now
    row.updated_at = now

    # Create the remediation case for actionable decisions if not already created.
    if decision in MEMBER_REMEDIATION_DECISIONS and not row.remediation_case_number:
        app = db.get(AppReviewApp, group_item.app_review_app_id)
        app_name = app.display_name if app else "Application"
        group_name = group_item.principal_display_name
        approver_suffix = _approver_suffix(row.approver_email, row.approver_name)
        if decision == "make_direct":
            request_type = "add_access"
            permission_level = group_item.app_role_name or "Direct access"
            justification = (
                f"Application review '{campaign.name}': convert {member_name} to a direct user on "
                f"'{app_name}'. Currently inherits access via group '{group_name}'. "
                f"Reviewer note: {note or 'No note provided.'}"
                f"{approver_suffix}"
            )
        else:  # remove
            request_type = "remove_access"
            permission_level = f"Membership of group '{group_name}'"
            justification = (
                f"Application review '{campaign.name}': remove {member_name} from group '{group_name}' "
                f"(inherited access to '{app_name}'). Note: group removal affects all resources the group grants. "
                f"Reviewer note: {note or 'No note provided.'}"
                f"{approver_suffix}"
            )
        request = crud.create_access_request(
            db,
            {
                "request_type": request_type,
                "status": "pending",
                "employee_email": member_email or member_name,
                "employee_name": member_name,
                "application": app_name,
                "permission_level": permission_level,
                "duration_type": "permanent",
                "business_justification": justification,
                "requested_by_email": actor.email,
                "requested_by_name": actor.name,
                "priority": "medium",
                "assigned_to_email": member_email or member_name,
                "assigned_to_name": member_name,
            },
        )
        row.remediation_case_number = request.case_number
        row.remediation_executed_at = now
        crud.create_audit_log(
            db,
            {
                "actor_email": actor.email,
                "actor_name": actor.name,
                "action": f"app_review_member_{decision}",
                "source": "application_review",
                "resource": request.case_number,
                "details": f"Member '{member_name}' {decision} on group '{group_name}' (campaign '{campaign.name}').{approver_suffix}",
                "status": "pending",
            },
        )

    db.commit()
    db.refresh(row)
    return row


def execute_remediations(
    db: Session,
    campaign: AppReviewCampaign,
    actor: AccessReviewActor,
) -> tuple[AppReviewCampaignDetail, list[str]]:
    """Turn direct-user reject/move decisions into remove_access remediation cases.

    Read-only Graph posture: we never write to Entra. Group-assignment rejections
    are recorded but not auto-remediated (group membership changes are broader and
    handled manually by the security team)."""
    require_admin(actor)
    items = (
        db.query(AppReviewItem)
        .filter(
            AppReviewItem.campaign_id == campaign.id,
            AppReviewItem.access_type == "direct_user",
            AppReviewItem.decision.in_(tuple(REMEDIATION_DECISIONS)),
            AppReviewItem.remediation_case_number.is_(None),
        )
        .all()
    )
    created_cases: list[str] = []
    now = _now()

    for item in items:
        app = db.get(AppReviewApp, item.app_review_app_id)
        app_name = app.display_name if app else "Application"
        approver_suffix = _approver_suffix(item.approver_email, item.approver_name)
        if item.decision == "move_group":
            justification = (
                f"Application review '{campaign.name}': move {item.principal_display_name} off direct access to "
                f"'{app_name}' and into group '{item.move_target_group}'. "
                f"Reviewer note: {item.decision_note or 'No note provided.'}"
                f"{approver_suffix}"
            )
        else:
            justification = (
                f"Application review '{campaign.name}': revoke direct access for {item.principal_display_name} "
                f"on '{app_name}' (role: {item.app_role_name or 'Default Access'}). "
                f"Reviewer note: {item.decision_note or 'No note provided.'}"
                f"{approver_suffix}"
            )
        request = crud.create_access_request(
            db,
            {
                "request_type": "remove_access",
                "status": "pending",
                "employee_email": item.principal_email or item.principal_display_name,
                "employee_name": item.principal_display_name,
                "application": app_name,
                "permission_level": item.app_role_name or "Direct access",
                "duration_type": "permanent",
                "business_justification": justification,
                "requested_by_email": actor.email,
                "requested_by_name": actor.name,
                "priority": "medium",
                "assigned_to_email": item.principal_email or item.principal_display_name,
                "assigned_to_name": item.principal_display_name,
            },
        )
        item.remediation_case_number = request.case_number
        item.remediation_executed_at = now
        item.updated_at = now
        created_cases.append(request.case_number)
        crud.create_audit_log(
            db,
            {
                "actor_email": actor.email,
                "actor_name": actor.name,
                "action": "app_review_remediation_case_created",
            "source": "application_review",
                "resource": request.case_number,
                "details": f"App review case created from campaign '{campaign.name}' for {app_name}.{approver_suffix}",
                "status": "pending",
            },
        )

    db.flush()
    counts = _campaign_counts(db, campaign.id)
    if campaign.status == "active" and counts["item_count"] > 0 and counts["pending_remediation_count"] == 0 and counts["decided_count"] >= counts["item_count"]:
        campaign.status = "completed"
        campaign.completed_at = now
    campaign.updated_at = now
    db.commit()
    db.refresh(campaign)
    return campaign_detail(db, campaign), created_cases


def delete_campaign(db: Session, campaign: AppReviewCampaign, actor: AccessReviewActor) -> UUID:
    require_admin(actor)
    campaign_id = campaign.id
    db.delete(campaign)
    db.commit()
    return campaign_id
