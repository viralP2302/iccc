from __future__ import annotations

from datetime import datetime
from uuid import UUID as PyUUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AppReviewCampaign(Base):
    """An application access review campaign (security-team, monthly cadence).

    Kept fully separate from the user-centric AccessReview* tables. A campaign
    snapshots a point-in-time view of enterprise apps + their owners + assigned
    users/groups from Microsoft Graph, then reviewers certify each app."""

    __tablename__ = "app_review_campaigns"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # "sso_enabled" (headline) | "all_applications"
    app_scope: Mapped[str] = mapped_column(String(32), default="sso_enabled", index=True)
    # "building" | "active" | "completed" | "failed"
    status: Mapped[str] = mapped_column(String(32), default="building", index=True)
    created_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(255), nullable=False)
    due_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    app_count: Mapped[int] = mapped_column(Integer, default=0)
    snapshot_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    snapshot_completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    snapshot_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AppReviewApp(Base):
    """One enterprise application captured in a campaign snapshot."""

    __tablename__ = "app_review_apps"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    campaign_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("app_review_campaigns.id", ondelete="CASCADE"),
        index=True,
    )
    sp_object_id: Mapped[str] = mapped_column(String(64), index=True)
    app_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    display_name: Mapped[str] = mapped_column(String(255), index=True)
    sso_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # saml | password | oidc | none (broader than sso_mode; includes OIDC/OAuth)
    sso_type: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    # internal | microsoft | third_party (where the app registration lives)
    app_source: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    account_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # first-pass risk signals surfaced in the review UI (see app_review_service)
    risk_flags: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    risk_level: Mapped[str] = mapped_column(String(16), default="none", index=True)
    # auto-classification verdict from the security checklist: "safe" | "flag" | "manual"
    classification: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    # list of {key, label, severity, outcome} for rules that fired
    classification_reasons: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    owners_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    owner_resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    direct_user_count: Mapped[int] = mapped_column(Integer, default=0)
    group_count: Mapped[int] = mapped_column(Integer, default=0)
    decided_count: Mapped[int] = mapped_column(Integer, default=0)
    # "pending" | "in_progress" | "submitted"
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    # set when the whole app is flagged for removal (unused/empty) -> remove_access case
    removal_case_number: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AppReviewItem(Base):
    """A single assignment row to certify: a user or a group assigned to an app."""

    __tablename__ = "app_review_items"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    campaign_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("app_review_campaigns.id", ondelete="CASCADE"),
        index=True,
    )
    app_review_app_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("app_review_apps.id", ondelete="CASCADE"),
        index=True,
    )
    # "user" | "group"
    principal_type: Mapped[str] = mapped_column(String(16), index=True)
    principal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    principal_display_name: Mapped[str] = mapped_column(String(255))
    principal_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    app_role_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    app_role_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # "direct_user" | "group_assignment"
    access_type: Mapped[str] = mapped_column(String(32), default="direct_user", index=True)
    assignment_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    group_member_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # true when this principal is eligible for / assigned a privileged directory role (PIM)
    privileged_pim: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    # "approve" | "reject" | "move_group" | null
    decision: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    move_target_group: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # business approver who authorised the remediation (reject / move_group)
    approver_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    approver_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    remediation_case_number: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    remediation_executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AppCatalogApp(Base):
    """Cached tenant-wide inventory of enterprise apps for the schedule picklist.

    Populated on demand from Microsoft Graph (list_enterprise_apps) so the create-
    schedule UI can offer a picklist without a live call every time. Independent of
    any campaign; `synced_at` tells the UI how fresh the cache is."""

    __tablename__ = "app_catalog"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    sp_object_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    app_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    display_name: Mapped[str] = mapped_column(String(255), index=True)
    sso_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sso_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    app_source: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    account_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    owners_json: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ReviewSchedule(Base):
    """A recurring (or one-time) automated review of a chosen set of apps.

    When due, the scheduler snapshots the selected apps into a new app-scoped
    campaign and auto-classifies each app via the security checklist."""

    __tablename__ = "review_schedules"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    owner_email: Mapped[str] = mapped_column(String(255), nullable=False)
    owner_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # "one_time" | "every_2_days" | "monthly" | "every_3_months" | "every_6_months" | "yearly"
    cadence: Mapped[str] = mapped_column(String(32), default="monthly", index=True)
    start_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # set once the T-1 "review starts tomorrow" reminder fires; cleared when next_run_at advances
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # "active" | "paused" | "completed"
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    created_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ReviewScheduleApp(Base):
    """One app selected for a review schedule (denormalized from the catalog)."""

    __tablename__ = "review_schedule_apps"
    __table_args__ = (UniqueConstraint("schedule_id", "sp_object_id", name="uq_review_schedule_app"),)

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    schedule_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("review_schedules.id", ondelete="CASCADE"),
        index=True,
    )
    sp_object_id: Mapped[str] = mapped_column(String(64), index=True)
    app_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    display_name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ReviewScheduleRun(Base):
    """A single execution of a review schedule (durable run history / audit trail)."""

    __tablename__ = "review_schedule_runs"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    schedule_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("review_schedules.id", ondelete="CASCADE"),
        index=True,
    )
    campaign_id: Mapped[PyUUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("app_review_campaigns.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # "scheduled" | "manual"
    trigger_type: Mapped[str] = mapped_column(String(16), default="scheduled")
    triggered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    # "building" | "completed" | "failed"
    status: Mapped[str] = mapped_column(String(32), default="building", index=True)
    safe_count: Mapped[int] = mapped_column(Integer, default=0)
    flag_count: Mapped[int] = mapped_column(Integer, default=0)
    manual_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class SecurityRule(Base):
    """An editable security-checklist rule that drives app auto-classification.

    Seeded with curated defaults; security admins can toggle, retune severity /
    outcome / threshold. Evaluated by security_rules_service.classify_app."""

    __tablename__ = "security_rules"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # "high" | "medium" | "low"
    severity: Mapped[str] = mapped_column(String(16), default="medium")
    # "flag" | "manual" | "safe"
    outcome: Mapped[str] = mapped_column(String(16), default="flag")
    # optional numeric threshold for count-based rules (e.g. direct users > N)
    threshold: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AppReviewGroupMemberDecision(Base):
    """A reviewer decision on a single member *inside* a group assignment.

    Group members are expanded live from Graph (not stored as AppReviewItem rows),
    so their decisions live here, keyed by (group_item_id, member_id). Kept separate
    from AppReviewItem so campaign progress/counts stay app/direct-user/group based.

    - approve:     keep member as-is (no remediation case)
    - make_direct: convert to a direct user on the app (creates an add_access case)
    - remove:      remove the member from the group (creates a remove_access case)"""

    __tablename__ = "app_review_group_member_decisions"
    __table_args__ = (UniqueConstraint("group_item_id", "member_id", name="uq_app_review_member_decision"),)

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    campaign_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("app_review_campaigns.id", ondelete="CASCADE"),
        index=True,
    )
    app_review_app_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("app_review_apps.id", ondelete="CASCADE"),
        index=True,
    )
    group_item_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("app_review_items.id", ondelete="CASCADE"),
        index=True,
    )
    member_id: Mapped[str] = mapped_column(String(64), index=True)
    member_display_name: Mapped[str] = mapped_column(String(255))
    member_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # "approve" | "make_direct" | "remove"
    decision: Mapped[str] = mapped_column(String(32), index=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # business approver who authorised the remediation (make_direct / remove)
    approver_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    approver_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    remediation_case_number: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    remediation_executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
