from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


AccessReviewScope = Literal["all", "user", "manager", "group"]
CampaignStatus = Literal["draft", "active", "completed"]
AssignmentStatus = Literal["pending", "in_progress", "submitted"]
ReviewDecision = Literal["keep", "revoke", "escalate"]
ReviewSuggestion = Literal["keep", "revoke", "escalate"]


class AccessReviewCampaignCreate(BaseModel):
    name: str = Field(min_length=3, max_length=255)
    scope_type: AccessReviewScope = "all"
    scope_value: str | None = None
    due_date: datetime | None = None
    status: CampaignStatus = "active"

    @field_validator("scope_value")
    @classmethod
    def trim_scope_value(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AccessReviewCampaignSummary(BaseModel):
    id: UUID
    name: str
    scope_type: str
    scope_value: str | None = None
    status: str
    due_date: datetime | None = None
    created_by_email: str
    created_by_name: str
    launched_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    assignment_count: int = 0
    item_count: int = 0
    decided_count: int = 0
    revoke_count: int = 0
    pending_revoke_count: int = 0
    progress_pct: int = 0


class AccessReviewAssignmentSummary(BaseModel):
    id: UUID
    campaign_id: UUID
    reviewer_email: str
    reviewer_name: str
    status: str
    due_at: datetime | None = None
    reminder_count: int = 0
    last_reminded_at: datetime | None = None
    submitted_at: datetime | None = None
    reviewee_count: int = 0
    item_count: int = 0
    decided_count: int = 0
    revoke_count: int = 0
    progress_pct: int = 0


class AccessReviewItemResponse(BaseModel):
    id: UUID
    campaign_id: UUID
    assignment_id: UUID
    source_access_request_id: UUID | None = None
    reviewee_email: str
    reviewee_name: str
    application: str
    permission_level: str | None = None
    access_source: str
    last_used_at: datetime | None = None
    ai_suggestion: str
    ai_reason: str
    decision: str | None = None
    decision_note: str | None = None
    decided_at: datetime | None = None
    revoke_case_number: str | None = None
    revoke_executed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AccessReviewRevieweeGroup(BaseModel):
    reviewee_email: str
    reviewee_name: str
    item_count: int
    decided_count: int
    revoke_count: int
    escalate_count: int
    suggested_revoke_count: int
    items: list[AccessReviewItemResponse]


class AccessReviewCampaignDetail(AccessReviewCampaignSummary):
    assignments: list[AccessReviewAssignmentSummary] = Field(default_factory=list)
    revoke_queue: list[AccessReviewItemResponse] = Field(default_factory=list)


class AccessReviewAssignmentDetail(AccessReviewAssignmentSummary):
    campaign: AccessReviewCampaignSummary
    reviewees: list[AccessReviewRevieweeGroup] = Field(default_factory=list)


class AccessReviewDecisionInput(BaseModel):
    item_id: UUID
    decision: ReviewDecision
    note: str | None = None


class AccessReviewDecisionSubmit(BaseModel):
    decisions: list[AccessReviewDecisionInput] = Field(min_length=1)


class AccessReviewDecisionSubmitResponse(BaseModel):
    assignment: AccessReviewAssignmentDetail
    updated_count: int


class AccessReviewExecuteResponse(BaseModel):
    campaign: AccessReviewCampaignDetail
    created_cases: list[str] = Field(default_factory=list)


class AccessReviewReminderResponse(BaseModel):
    assignment: AccessReviewAssignmentSummary
    delivered: bool = False
    message: str


class AccessReviewDeleteResponse(BaseModel):
    ok: bool
    deleted_id: UUID


class AccessReviewSeedResponse(BaseModel):
    ok: bool
    campaign_id: UUID | None = None
    message: str


class AccessReviewORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)
