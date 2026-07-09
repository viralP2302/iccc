from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CaseCreate(BaseModel):
    request_type: str
    status: str = "pending"
    openclaw_session_id: str | None = None
    conversation_id: UUID | int | str | None = None
    workflow_type: str | None = None
    workflow_payload_json: dict[str, Any] | None = None
    draft_payload: dict[str, Any] | None = None
    current_step: int = Field(default=1, ge=1, le=4)
    employee_email: str
    employee_name: str
    employee_department: str | None = None
    employee_job_title: str | None = None
    application: str | None = None
    permission_level: str | None = None
    duration_type: str = "permanent"
    business_justification: str | None = None
    requested_by_email: str
    requested_by_name: str
    assigned_to_email: str | None = None
    assigned_to_name: str | None = None
    priority: str = "medium"

    @model_validator(mode="after")
    def validate_shape(self) -> "CaseCreate":
        if self.status == "draft":
            if not self.workflow_type:
                raise ValueError("workflow_type is required for draft cases")
            if not self.draft_payload:
                raise ValueError("draft_payload is required for draft cases")
            return self

        required_fields = {
            "application": self.application,
            "permission_level": self.permission_level,
            "business_justification": self.business_justification,
        }
        missing = [field for field, value in required_fields.items() if not value]
        if missing:
            raise ValueError(f"Missing required fields for submitted case: {', '.join(missing)}")
        return self


class CaseUpdate(BaseModel):
    status: str | None = None
    priority: str | None = None
    workflow_type: str | None = None
    workflow_payload_json: dict[str, Any] | None = None
    draft_payload: dict[str, Any] | None = None
    current_step: int | None = Field(default=None, ge=1, le=4)
    conversation_id: UUID | int | str | None = None
    openclaw_session_id: str | None = None
    employee_email: str | None = None
    employee_name: str | None = None
    employee_department: str | None = None
    employee_job_title: str | None = None
    application: str | None = None
    permission_level: str | None = None
    duration_type: str | None = None
    business_justification: str | None = None
    requested_by_email: str | None = None
    requested_by_name: str | None = None
    assigned_to_email: str | None = None
    assigned_to_name: str | None = None
    rejection_reason: str | None = None
    access_expiry: datetime | None = None


class StatusUpdate(BaseModel):
    action: str
    actor_email: str
    actor_name: str
    notes: str | None = None
    assigned_to_email: str | None = None
    assigned_to_name: str | None = None


class CaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_number: str
    jira_ticket_id: str | None = None
    jira_ticket_url: str | None = None
    request_type: str
    workflow_type: str | None = None
    status: str
    priority: str
    workflow_payload_json: dict[str, Any] | None = None
    draft_payload: dict[str, Any] | None = None
    current_step: int = 1
    employee_email: str
    employee_name: str
    employee_department: str | None = None
    employee_job_title: str | None = None
    application: str | None = None
    permission_level: str | None = None
    duration_type: str
    access_expiry: datetime | None = None
    business_justification: str | None = None
    requested_by_email: str
    requested_by_name: str
    assigned_to_email: str | None = None
    assigned_to_name: str | None = None
    approved_by_email: str | None = None
    rejection_reason: str | None = None
    sla_due_at: datetime | None = None
    sla_breached: bool
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class DashboardStatsResponse(BaseModel):
    total_requests: int
    pending_count: int
    approved_today: int
    sla_breaches: int
    onboarded_30d: int
    offboarded_30d: int


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    timestamp: datetime
    actor_email: str
    actor_name: str
    action: str
    resource: str
    details: str | None = None
    ip_address: str | None = None
    status: str


class NotificationItemResponse(BaseModel):
    id: UUID
    created_at: datetime
    title: str
    message: str
    action: str
    status: str
    direction: Literal["sent", "received", "system"]
    channel: Literal["teams", "system"]
    case_number: str | None = None
    case_status: str | None = None
    actor_email: str | None = None
    actor_name: str | None = None
    recipient_email: str | None = None
    recipient_name: str | None = None
    jira_ticket_url: str | None = None
    href: str | None = None


class NotificationFeedResponse(BaseModel):
    items: list[NotificationItemResponse] = Field(default_factory=list)


class GraphUserResponse(BaseModel):
    id: str
    display_name: str
    email: str
    job_title: str | None = None
    department: str | None = None
    office_location: str | None = None
    phone: str | None = None
    account_enabled: bool | None = None


class GraphManagerResponse(BaseModel):
    success: bool = False
    display_name: str | None = None
    email: str | None = None
    job_title: str | None = None
    error: str | None = None


class EntitlementItemResponse(BaseModel):
    app: str
    level: str
    status: str | None = None
    detail: str | None = None
    source: str | None = None
    confidence: str | None = None
    recorded_at: datetime | None = None
    assigned_to: str | None = None
    reference_id: str | None = None


class DeviceEvidenceResponse(BaseModel):
    id: str | None = None
    name: str
    operating_system: str | None = None
    operating_system_version: str | None = None
    trust_type: str | None = None
    is_managed: bool | None = None
    is_compliant: bool | None = None
    last_sign_in_at: datetime | None = None
    approximate_last_sign_in_at: datetime | None = None
    profile_type: str | None = None
    source: str | None = None


class EntitlementItemWithEvidenceResponse(EntitlementItemResponse):
    device_details: list[DeviceEvidenceResponse] = Field(default_factory=list)


class EntitlementEvidenceSummaryResponse(BaseModel):
    direct_group_count: int
    transitive_group_count: int
    classified_group_count: int
    license_count: int
    app_role_assignment_count: int
    registered_device_count: int
    owned_device_count: int
    warnings: list[str]
    statuses: dict[str, str]


class EntitlementRawEvidenceResponse(BaseModel):
    direct_groups: list[EntitlementItemResponse] = Field(default_factory=list)


class UserEntitlementsResponse(BaseModel):
    profile: GraphUserResponse
    applications: list[EntitlementItemWithEvidenceResponse]
    infrastructure: list[EntitlementItemWithEvidenceResponse]
    licenses: list[EntitlementItemWithEvidenceResponse]
    evidence_summary: EntitlementEvidenceSummaryResponse
    raw_evidence: EntitlementRawEvidenceResponse | None = None


class RemovalOptionResponse(BaseModel):
    id: str
    label: str
    source_type: Literal["direct_app_assignment", "group_inherited_access", "license_bundle", "infrastructure_access"]
    source: str | None = None
    confidence: str | None = None
    recommended_action: str
    impact_summary: str
    warnings: list[str] = Field(default_factory=list)
    graph_reference_id: str | None = None
    group_name: str | None = None
    group_id: str | None = None
    group_owner_names: list[str] = Field(default_factory=list)
    group_owner_emails: list[str] = Field(default_factory=list)
    group_member_count: int | None = None
    raw_detail: str | None = None
    assignment_source: str | None = None
    included_services: list[dict] = Field(default_factory=list)
    consumed_units: int | None = None
    prepaid_units: dict | None = None
    # --- Usage intelligence (best-effort; depends on AuditLog/SignInActivity perms) ---
    last_used_at: str | None = None
    days_inactive: int | None = None
    usage_status: Literal["active", "dormant", "unknown"] = "unknown"
    usage_source: str | None = None
    usage_note: str | None = None
    revoke_priority: Literal["high", "medium", "low"] = "low"


class RemovalUsageMetaResponse(BaseModel):
    available: bool = False
    source: str | None = None
    message: str | None = None
    lookback_days: int = 90
    dormant_threshold_days: int = 60
    dormant_count: int = 0


class RemovalOptionsSummaryResponse(BaseModel):
    total: int
    direct_app_assignment: int = 0
    group_inherited_access: int = 0
    license_bundle: int = 0
    infrastructure_access: int = 0


class UserRemovalOptionsResponse(BaseModel):
    profile: GraphUserResponse
    options: list[RemovalOptionResponse]
    summary: RemovalOptionsSummaryResponse
    usage: RemovalUsageMetaResponse | None = None


class EntitlementSourceResponse(BaseModel):
    id: str
    resource_name: str
    source_type: Literal["direct_app_assignment", "group_membership", "license_bundle", "directory_role", "platform_access"]
    source_name: str | None = None
    source_id: str | None = None
    is_directly_removable: bool = False
    recommended_action: str
    impact_summary: str
    approver_hint: str
    group_owner_names: list[str] = Field(default_factory=list)
    group_owner_emails: list[str] = Field(default_factory=list)
    group_member_count: int | None = None
    graph_evidence: dict = Field(default_factory=dict)


class EntitlementSourceSummaryResponse(BaseModel):
    total: int
    direct_app_assignment: int = 0
    group_membership: int = 0
    license_bundle: int = 0
    directory_role: int = 0
    platform_access: int = 0


class UserEntitlementSourcesResponse(BaseModel):
    profile: GraphUserResponse
    entitlements: list[EntitlementSourceResponse]
    summary: EntitlementSourceSummaryResponse


class CostOptimizationAppResponse(BaseModel):
    app: str
    source: str | None = None
    assigned_to: str | None = None
    recorded_at: datetime | None = None
    last_used_at: datetime | None = None
    days_inactive: int | None = None
    monthly_cost_usd: float | None = None
    estimated_monthly_waste_usd: float = 0
    status: str
    confidence: str | None = None
    reference_id: str | None = None
    notes: str | None = None
    usage_source: str | None = None
    matched_app_name: str | None = None
    matched_resource_name: str | None = None
    matched_app_sign_in: bool | None = None
    usage_confidence: str | None = None
    detail: str | None = None
    device_details: list[DeviceEvidenceResponse] = Field(default_factory=list)
    source_type: str | None = None
    cleanup_path: str | None = None
    is_directly_removable: bool = False
    impact_summary: str | None = None
    approver_hint: str | None = None
    included_services: list[dict] = Field(default_factory=list)
    assignment_source: str | None = None
    source_id: str | None = None
    source_name: str | None = None
    assignment_type: str | None = None
    assigned_by_group_id: str | None = None
    assigned_by_group_name: str | None = None
    sku_id: str | None = None
    sku_part_number: str | None = None
    service_plan_names: list[str] = Field(default_factory=list)
    pricing_source: str | None = None
    pricing_confidence: str | None = None
    recommendation: str | None = None
    cleanup_route: str | None = None
    can_estimate_savings: bool = False
    is_finance_approved_price: bool = False


class CostOptimizationSummaryResponse(BaseModel):
    monthly_cost_total: float
    potential_monthly_savings: float
    potential_annual_savings: float
    inactive_app_count: int
    assigned_app_count: int
    warnings: list[str] = Field(default_factory=list)
    optimization_priority: str
    usage_signal: str
    priced_assignment_count: int = 0
    unpriced_assignment_count: int = 0
    finance_approved_monthly_total: float = 0
    estimated_monthly_total: float = 0
    unknown_monthly_total: float | None = None
    usage_verified_count: int = 0
    usage_unknown_count: int = 0
    report_period: str | None = None
    data_freshness_at: str | None = None


class UserCostOptimizationResponse(BaseModel):
    profile: GraphUserResponse
    summary: CostOptimizationSummaryResponse
    apps: list[CostOptimizationAppResponse]


class ConversationStartRequest(BaseModel):
    session_id: str
    user_email: str | None = None
    intent: str | None = None


class ConversationStartResponse(BaseModel):
    conversation_id: int
    ok: bool = True


class ConversationMessageCreate(BaseModel):
    conversation_id: int | str
    role: str
    content: str
    case_number: str | None = None


class ConversationMessageResponse(BaseModel):
    id: str
    role: str
    content: str
    case_number: str | None = None
    created_at: str


class ConversationSummaryResponse(BaseModel):
    id: int
    legacy_id: str | None = None
    openclaw_session_id: str | None = None
    user_email: str | None = None
    intent: str | None = None
    title: str | None = None
    case_count: int = 0
    started_at: str
    updated_at: str


class ConversationDeleteResponse(BaseModel):
    conversation_id: int
    legacy_id: str | None = None
    openclaw_session_id: str | None = None
    openclaw_deleted: bool = False
    ok: bool = True


class ConversationPromptSuggestionsResponse(BaseModel):
    conversation_id: int | None = None
    suggestions: list[str] = Field(default_factory=list)
    based_on: str | None = None


class SuggestionItemResponse(BaseModel):
    application: str
    permission_level: str
    frequency_count: int
    frequency_pct: int
    confidence: str


class SuggestionsResponse(BaseModel):
    role: str
    department: str
    suggestions: list[SuggestionItemResponse]
    based_on_db: bool
    total_similar_employees: int


class AgentStatus(str, Enum):
    ok = "ok"
    needs_clarification = "needs_clarification"
    action_complete = "action_complete"
    error = "error"


class CardType(str, Enum):
    person = "person"
    case = "case"
    approval = "approval"
    suggestion = "suggestion"
    stats = "stats"
    error = "error"


class AgentMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None
    conversation_id: int | None = None
    user_email: str | None = None


class WorkflowType(str, Enum):
    onboarding = "onboarding"
    offboarding = "offboarding"


class WorkflowDraftStatus(str, Enum):
    draft = "draft"
    submitted = "submitted"
    abandoned = "abandoned"


class PersonCardPerson(BaseModel):
    id: str | None = None
    display_name: str
    email: str
    job_title: str | None = None
    department: str | None = None
    office_location: str | None = None
    account_enabled: bool | None = None
    evidence: list[str] = Field(default_factory=list)
    app_count: int | None = None
    license_count: int | None = None
    application_preview: list[str] = Field(default_factory=list)
    license_preview: list[str] = Field(default_factory=list)
    group_count: int | None = None
    device_count: int | None = None
    monthly_license_cost: float | None = None
    warnings: list[str] = Field(default_factory=list)


class PersonCard(BaseModel):
    card_type: Literal["person"] = "person"
    title: str
    people: list[PersonCardPerson] = Field(default_factory=list)
    prompt: str | None = None
    expanded_sections: list[str] = Field(default_factory=list)
    risk_score: float | None = None


class CaseCard(BaseModel):
    card_type: Literal["case"] = "case"
    title: str
    case_number: str
    status: str
    request_type: str | None = None
    employee_name: str | None = None
    employee_email: str | None = None
    application: str | None = None
    permission_level: str | None = None
    approver: str | None = None
    sla_due_at: str | None = None
    jira_ticket_url: str | None = None
    summary: str | None = None


class ApprovalCard(BaseModel):
    card_type: Literal["approval"] = "approval"
    title: str
    case_number: str
    employee_name: str | None = None
    application: str | None = None
    permission_level: str | None = None
    justification: str | None = None
    sla_due_at: str | None = None
    recommended_action: Literal["approve", "reject", "review"] | None = None


class SuggestionCardItem(BaseModel):
    application: str
    permission_level: str
    confidence: str | None = None
    rationale: str | None = None
    selected: bool = False


class SuggestionCard(BaseModel):
    card_type: Literal["suggestion"] = "suggestion"
    title: str
    employee_name: str | None = None
    role: str | None = None
    department: str | None = None
    items: list[SuggestionCardItem] = Field(default_factory=list)
    based_on: str | None = None


class StatsMetric(BaseModel):
    label: str
    value: str
    detail: str | None = None


class StatsCard(BaseModel):
    card_type: Literal["stats"] = "stats"
    title: str
    metrics: list[StatsMetric] = Field(default_factory=list)


class ErrorCard(BaseModel):
    card_type: Literal["error"] = "error"
    title: str
    message: str
    recoverable: bool = True
    retry_label: str | None = "Retry"


AgentCard = Annotated[
    PersonCard | CaseCard | ApprovalCard | SuggestionCard | StatsCard | ErrorCard,
    Field(discriminator="card_type"),
]


class AgentResponseEnvelope(BaseModel):
    status: AgentStatus
    reply: str
    cards: list[AgentCard] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    action: str | None = None
    case_number: str | None = None
    conversation_id: int | None = None
    session_id: str | None = None
    redirect_params: dict[str, str] = Field(default_factory=dict)
    source: str = "verified_assistant"

    @field_validator(
        "cards",
        "risk_flags",
        "suggestions",
        "clarification_questions",
        "missing_fields",
        mode="before",
    )
    @classmethod
    def default_empty_lists(cls, value: Any) -> Any:
        if value is None:
            return []
        return value

    @field_validator("redirect_params", mode="before")
    @classmethod
    def default_empty_redirect_params(cls, value: Any) -> Any:
        if value is None:
            return {}
        return value


class WorkflowDocumentExtractionResponse(BaseModel):
    success: bool
    filename: str
    extracted_text: str | None = None
    extracted_fields: dict[str, Any] = Field(default_factory=dict)
    detected_apps: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None


class WorkflowDraftCreateRequest(BaseModel):
    workflow_type: WorkflowType
    user_email: str | None = None
    current_step: int = Field(default=1, ge=1, le=4)
    conversation_id: int | str | None = None
    openclaw_session_id: str | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)
    uploaded_document_name: str | None = None
    uploaded_document_text: str | None = None
    extracted_fields_json: dict[str, Any] | None = None


class WorkflowDraftUpdateRequest(BaseModel):
    status: WorkflowDraftStatus | None = None
    current_step: int | None = Field(default=None, ge=1, le=4)
    conversation_id: int | str | None = None
    openclaw_session_id: str | None = None
    payload_json: dict[str, Any] | None = None
    uploaded_document_name: str | None = None
    uploaded_document_text: str | None = None
    extracted_fields_json: dict[str, Any] | None = None


class WorkflowDraftResponse(BaseModel):
    id: str
    workflow_type: WorkflowType
    status: WorkflowDraftStatus
    current_step: int
    user_email: str
    conversation_id: int | None = None
    openclaw_session_id: str | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)
    uploaded_document_name: str | None = None
    uploaded_document_text: str | None = None
    extracted_fields_json: dict[str, Any] | None = None
    submitted_case_number: str | None = None
    created_at: datetime
    updated_at: datetime


class WorkflowDraftSubmitResponse(BaseModel):
    success: bool
    draft: WorkflowDraftResponse
    case: CaseResponse | None = None
    notification_status: str | None = None
    notification_message: str | None = None
    error: str | None = None


class WorkflowOptionSetResponse(BaseModel):
    departments: list[str] = Field(default_factory=list)
    office_locations: list[str] = Field(default_factory=list)
    employee_types: list[str] = Field(default_factory=list)
    offboarding_reasons: list[str] = Field(default_factory=list)
    onboarding_employee_types: list[str] = Field(default_factory=list)


class LicenceInfoResponse(BaseModel):
    name: str
    sku: str | None = None
    cost_per_user_month: float | None = None
    includes: list[str] = Field(default_factory=list)


class WorkflowReviewSummaryRequest(BaseModel):
    workflow_type: WorkflowType
    payload_json: dict[str, Any] = Field(default_factory=dict)


class WorkflowReviewSummaryResponse(BaseModel):
    workflow_type: WorkflowType
    normalized_access: list[str] = Field(default_factory=list)
    included_access: dict[str, list[str]] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    estimated_monthly_cost: float = 0
    approver_name: str | None = None
    approver_email: str | None = None
    jira_project: str
    sla_hours: int
    risk_flags: list[str] = Field(default_factory=list)


class AccessTemplateInsightResponse(BaseModel):
    role: str
    department: str
    business_unit: str
    license_apps: list[str] = Field(default_factory=list)
    additional_access: list[str] = Field(default_factory=list)
    security_groups: list[str] = Field(default_factory=list)
    notes: str | None = None
    cost_estimate: float | None = None


class ToolCaseCreateResponse(BaseModel):
    ok: bool
    case: CaseResponse | None = None
    jira_ticket_key: str | None = None
    jira_ticket_url: str | None = None
    notification_status: str | None = None
    notification_message: str | None = None


class ToolCaseStatusResponse(BaseModel):
    ok: bool
    case: CaseResponse | None = None


class ToolApprovalRequest(BaseModel):
    actor_email: str | None = None
    actor_name: str | None = None
    reason: str | None = None


class ToolNotifyRequest(BaseModel):
    case_number: str
    requested_by_email: str | None = None
    requested_by_name: str | None = None
    jira_ticket_key: str | None = None
    jira_ticket_url: str | None = None


class ToolNotifyResponse(BaseModel):
    ok: bool
    delivery_status: str
    message: str


class ToolUserMatch(BaseModel):
    card_type: Literal["person"] = "person"
    name: str
    upn: str
    title: str | None = None
    department: str | None = None
    office_location: str | None = None
    assigned_apps: list[str] = Field(default_factory=list)
    licence_cost_monthly: float | None = None
    match_score: int | None = None


class ToolSearchUserResponse(BaseModel):
    success: bool
    query: str
    fuzzy: bool
    count: int
    matches: list[ToolUserMatch] = Field(default_factory=list)
    error: str | None = None


class ToolLicenceItem(BaseModel):
    name: str
    sku: str | None = None


class ToolDeviceItem(BaseModel):
    name: str
    os: str | None = None


class ToolEntitlementsResponse(BaseModel):
    success: bool
    upn: str
    assigned_apps: list[str] = Field(default_factory=list)
    licences: list[ToolLicenceItem] = Field(default_factory=list)
    groups: list[str] = Field(default_factory=list)
    groups_count: int | None = None
    devices: list[ToolDeviceItem] = Field(default_factory=list)
    devices_count: int | None = None
    licence_cost_monthly: float | None = None
    error: str | None = None


class ToolCreateCaseRequest(BaseModel):
    target_upn: str
    target_name: str
    apps: list[str] = Field(min_length=1)
    action_type: Literal["add_access", "remove_access"]
    requester_email: str
    justification: str
    priority: Literal["normal", "high", "critical"] = "normal"
    assigned_to_email: str | None = None
    assigned_to_name: str | None = None
    conversation_id: int | None = None
    openclaw_session_id: str | None = None


class ToolCreateCaseResponse(BaseModel):
    success: bool
    case_number: str | None = None
    jira_key: str | None = None
    status: str | None = None
    conversation_id: int | None = None
    manager_email: str | None = None
    manager_name: str | None = None
    manager_resolved: bool = False
    error: str | None = None


class ToolCaseStatusCard(BaseModel):
    card_type: Literal["case"] = "case"
    case_number: str
    target_name: str
    target_upn: str
    apps_requested: list[str] = Field(default_factory=list)
    action_type: str
    status: str
    requester: str
    approver: str | None = None
    priority: str
    jira_key: str | None = None
    jira_url: str | None = None
    created_at: str
    sla_deadline: str | None = None


class ToolApprovalActionRequest(BaseModel):
    approver_email: str
    approver_name: str
    notes: str | None = None
    reason: str | None = None


class ToolApprovalActionResponse(BaseModel):
    success: bool
    case_number: str
    new_status: str | None = None
    approver: str | None = None
    audit_id: str | None = None
    error: str | None = None


class ToolCaseStatusResponseV2(BaseModel):
    success: bool
    case: ToolCaseStatusCard | None = None
    error: str | None = None


class ToolDashboardStatsResponse(BaseModel):
    success: bool
    pending_cases: int
    approved_today: int
    rejected_today: int
    avg_approval_hours: float | None = None
    active_licences: int
    waste_estimate_monthly: float | None = None
    error: str | None = None


class ToolSuggestionsCard(BaseModel):
    card_type: Literal["suggestion"] = "suggestion"
    role: str
    department: str
    suggested_apps: list[str] = Field(default_factory=list)
    peer_adoption_pct: dict[str, int] = Field(default_factory=dict)


class ToolSuggestionsResponseV2(BaseModel):
    success: bool
    card: ToolSuggestionsCard
    error: str | None = None


class ToolNotifyRequestV2(BaseModel):
    recipient_email: str
    case_number: str
    notification_type: Literal["approval_requested", "sla_reminder", "escalation", "case_resolved"]
    escalation: bool = False


class ToolNotifyResponseV2(BaseModel):
    success: bool
    delivered: bool
    channel: str
    timestamp: str
    error: str | None = None


class MCPToolDefinition(BaseModel):
    name: str
    description: str
    inputSchema: dict[str, object]


class MCPToolsManifestResponse(BaseModel):
    tools: list[MCPToolDefinition]


class MCPToolCallRequest(BaseModel):
    name: str
    input: dict[str, object] = Field(default_factory=dict)

