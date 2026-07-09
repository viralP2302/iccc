from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


AppReviewScope = Literal["sso_enabled", "all_applications"]
AppCampaignStatus = Literal["building", "active", "completed", "failed"]
AppReviewDecision = Literal["approve", "reject", "move_group"]


class AppReviewOwner(BaseModel):
    display_name: str
    email: str | None = None


class AppReviewCampaignCreate(BaseModel):
    name: str = Field(min_length=3, max_length=255)
    app_scope: AppReviewScope = "sso_enabled"
    due_date: datetime | None = None

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        return value.strip()


class AppReviewCampaignSummary(BaseModel):
    id: UUID
    name: str
    app_scope: str
    status: str
    created_by_email: str
    created_by_name: str
    due_date: datetime | None = None
    app_count: int = 0
    snapshot_started_at: datetime | None = None
    snapshot_completed_at: datetime | None = None
    snapshot_error: str | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    item_count: int = 0
    decided_count: int = 0
    reject_count: int = 0
    move_count: int = 0
    pending_remediation_count: int = 0
    progress_pct: int = 0
    # donut / KPI rollups
    enabled_app_count: int = 0
    disabled_app_count: int = 0
    reviewed_app_count: int = 0
    pending_app_count: int = 0
    flagged_app_count: int = 0
    resolved_count: int = 0
    sso_type_breakdown: dict[str, int] = Field(default_factory=dict)
    app_source_breakdown: dict[str, int] = Field(default_factory=dict)


class AppReviewItemResponse(BaseModel):
    id: UUID
    campaign_id: UUID
    app_review_app_id: UUID
    principal_type: str
    principal_id: str | None = None
    principal_display_name: str
    principal_email: str | None = None
    app_role_id: str | None = None
    app_role_name: str | None = None
    # normalized: "privileged" | "standard" | "default_access"
    app_role_tier: str = "default_access"
    access_type: str
    assignment_id: str | None = None
    group_member_count: int | None = None
    # eligible for / assigned a privileged directory role (PIM) — surfaced as a chip
    privileged_pim: bool = False
    decision: str | None = None
    decision_note: str | None = None
    move_target_group: str | None = None
    approver_email: str | None = None
    approver_name: str | None = None
    decided_by_email: str | None = None
    decided_at: datetime | None = None
    remediation_case_number: str | None = None
    remediation_executed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AppReviewAppSummary(BaseModel):
    id: UUID
    campaign_id: UUID
    sp_object_id: str
    app_id: str | None = None
    display_name: str
    sso_mode: str | None = None
    sso_type: str | None = None
    app_source: str | None = None
    account_enabled: bool | None = None
    owners: list[AppReviewOwner] = Field(default_factory=list)
    owner_resolved: bool = False
    direct_user_count: int = 0
    group_count: int = 0
    item_count: int = 0
    decided_count: int = 0
    risk_flags: list[str] = Field(default_factory=list)
    risk_level: str = "none"
    # auto-classification verdict from the security checklist
    classification: str | None = None
    classification_reasons: list[dict] = Field(default_factory=list)
    status: str
    progress_pct: int = 0
    removal_case_number: str | None = None


class AppReviewAppDetail(AppReviewAppSummary):
    campaign: AppReviewCampaignSummary
    direct_users: list[AppReviewItemResponse] = Field(default_factory=list)
    groups: list[AppReviewItemResponse] = Field(default_factory=list)


class AppReviewCampaignDetail(AppReviewCampaignSummary):
    apps: list[AppReviewAppSummary] = Field(default_factory=list)


class AppReviewCampaignStatus(BaseModel):
    id: UUID
    status: str
    app_count: int = 0
    snapshot_started_at: datetime | None = None
    snapshot_completed_at: datetime | None = None
    snapshot_error: str | None = None
    built: bool = False


AppReviewMemberDecision = Literal["approve", "make_direct", "remove"]


class AppReviewGroupMember(BaseModel):
    id: str | None = None
    display_name: str
    email: str | None = None
    # populated from stored per-member decisions (see AppReviewGroupMemberDecision)
    decision: AppReviewMemberDecision | None = None
    decision_note: str | None = None
    remediation_case_number: str | None = None
    approver_email: str | None = None
    approver_name: str | None = None
    decided_by_email: str | None = None
    decided_at: datetime | None = None


class AppReviewGroupMembersResponse(BaseModel):
    item_id: UUID
    group: str
    status: str
    error: str | None = None
    count: int = 0
    members: list[AppReviewGroupMember] = Field(default_factory=list)


class AppReviewMemberDecisionRequest(BaseModel):
    member_id: str
    member_display_name: str
    member_email: str | None = None
    decision: AppReviewMemberDecision
    note: str | None = None
    approver_email: str | None = None
    approver_name: str | None = None


class AppReviewMemberDecisionResponse(BaseModel):
    member_id: str
    decision: AppReviewMemberDecision
    decision_note: str | None = None
    remediation_case_number: str | None = None
    approver_email: str | None = None
    approver_name: str | None = None
    decided_by_email: str | None = None
    decided_at: datetime | None = None


class AppReviewDecisionInput(BaseModel):
    item_id: UUID
    decision: AppReviewDecision
    note: str | None = None
    move_target_group: str | None = None
    approver_email: str | None = None
    approver_name: str | None = None


class AppReviewDecisionSubmit(BaseModel):
    decisions: list[AppReviewDecisionInput] = Field(min_length=1)


class AppReviewDecisionSubmitResponse(BaseModel):
    campaign: AppReviewCampaignSummary
    updated_count: int


class AppReviewExecuteResponse(BaseModel):
    campaign: AppReviewCampaignDetail
    created_cases: list[str] = Field(default_factory=list)


class AppReviewDeleteResponse(BaseModel):
    ok: bool
    deleted_id: UUID


class AppReviewUsageResponse(BaseModel):
    app_id: UUID
    status: str
    error: str | None = None
    # principal_id -> last sign-in ISO timestamp for this app
    last_by_user: dict[str, str] = Field(default_factory=dict)


class AppReviewRemoveAppResponse(BaseModel):
    app: AppReviewAppSummary
    case_number: str


class AppReviewApiPermission(BaseModel):
    resource: str
    count: int


class AppReviewSignInEvent(BaseModel):
    created_at: str | None = None
    success: bool | None = None
    ip: str | None = None
    client_app: str | None = None
    device: str | None = None
    location: str | None = None


class AppReviewUserCore(BaseModel):
    id: str | None = None
    display_name: str | None = None
    email: str | None = None
    account_enabled: bool | None = None
    created_at: str | None = None
    last_sign_in_overall: str | None = None
    last_non_interactive: str | None = None
    error: str | None = None


class AppReviewAppSignins(BaseModel):
    status: str = "ok"
    error: str | None = None
    count: int = 0
    capped: bool = False
    last: str | None = None
    recent: list[AppReviewSignInEvent] = Field(default_factory=list)


class AppReviewRoleCapability(BaseModel):
    name: str
    description: str | None = None
    privileged: bool | None = None
    is_builtin: bool | None = None
    action_count: int = 0
    capabilities: list[str] = Field(default_factory=list)
    assigned_via: list[str] = Field(default_factory=list)


class AppReviewRoleSection(BaseModel):
    status: str = "ok"
    error: str | None = None
    roles: list[str] = Field(default_factory=list)
    details: list[AppReviewRoleCapability] = Field(default_factory=list)


class AppReviewUserActivityResponse(BaseModel):
    status: str
    error: str | None = None
    user: AppReviewUserCore | None = None
    app_signins: AppReviewAppSignins = Field(default_factory=AppReviewAppSignins)
    directory_roles: AppReviewRoleSection = Field(default_factory=AppReviewRoleSection)
    pim_eligible_roles: AppReviewRoleSection = Field(default_factory=AppReviewRoleSection)


class AppReviewPermissionsResponse(BaseModel):
    app_id: UUID
    status: str
    error: str | None = None
    delegated_scopes: list[str] = Field(default_factory=list)
    app_permissions: list[AppReviewApiPermission] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# App catalog (cached picklist)
# --------------------------------------------------------------------------- #
class CatalogApp(BaseModel):
    sp_object_id: str
    app_id: str | None = None
    display_name: str
    sso_type: str | None = None
    app_source: str | None = None
    account_enabled: bool | None = None


class AppCatalogResponse(BaseModel):
    synced_at: datetime | None = None
    count: int = 0
    apps: list[CatalogApp] = Field(default_factory=list)


class AppCatalogRefreshResponse(BaseModel):
    status: str = "refreshing"


# --------------------------------------------------------------------------- #
# Review schedules
# --------------------------------------------------------------------------- #
ReviewCadence = Literal["one_time", "every_2_days", "monthly", "every_3_months", "every_6_months", "yearly"]


class ReviewScheduleAppInput(BaseModel):
    sp_object_id: str
    app_id: str | None = None
    display_name: str


class ReviewScheduleCreate(BaseModel):
    name: str
    owner_email: str
    owner_name: str
    cadence: ReviewCadence
    start_date: datetime
    apps: list[ReviewScheduleAppInput] = Field(min_length=1)


class ReviewScheduleUpdate(BaseModel):
    name: str | None = None
    status: Literal["active", "paused", "completed"] | None = None
    cadence: ReviewCadence | None = None


class ReviewScheduleAppResponse(BaseModel):
    sp_object_id: str
    app_id: str | None = None
    display_name: str


class ReviewScheduleRunResponse(BaseModel):
    id: UUID
    campaign_id: UUID | None = None
    trigger_type: str
    triggered_at: datetime
    status: str
    safe_count: int = 0
    flag_count: int = 0
    manual_count: int = 0
    error: str | None = None


class ReviewScheduleSummary(BaseModel):
    id: UUID
    name: str
    owner_email: str
    owner_name: str
    cadence: str
    start_date: datetime
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    status: str
    app_count: int = 0
    # How many reports (runs) this schedule has produced so far.
    run_count: int = 0
    completed_run_count: int = 0
    created_by_email: str
    created_by_name: str
    created_at: datetime
    latest_run: ReviewScheduleRunResponse | None = None


class ReviewScheduleDetail(ReviewScheduleSummary):
    apps: list[ReviewScheduleAppResponse] = Field(default_factory=list)
    runs: list[ReviewScheduleRunResponse] = Field(default_factory=list)


class ReviewScheduleDeleteResponse(BaseModel):
    ok: bool
    deleted_id: UUID


class ReviewScheduleRunNowResponse(BaseModel):
    run: ReviewScheduleRunResponse


class NotificationChannelResult(BaseModel):
    ok: bool
    message: str


class ReviewScheduleTestNotifyResponse(BaseModel):
    owner_email: str
    teams: NotificationChannelResult
    email: NotificationChannelResult


# --------------------------------------------------------------------------- #
# Security checklist rules
# --------------------------------------------------------------------------- #
class SecurityRuleResponse(BaseModel):
    id: UUID
    key: str
    label: str
    description: str | None = None
    enabled: bool
    severity: str
    outcome: str
    threshold: int | None = None
    updated_by_email: str | None = None
    updated_at: datetime


class SecurityRuleUpdate(BaseModel):
    enabled: bool | None = None
    severity: Literal["high", "medium", "low"] | None = None
    outcome: Literal["flag", "manual", "safe"] | None = None
    threshold: int | None = None
