from __future__ import annotations

from datetime import datetime
from uuid import UUID as PyUUID, uuid4

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    entra_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    display_name: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    job_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    department: Mapped[str | None] = mapped_column(String(255), nullable=True)
    office_location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AccessRequest(Base):
    __tablename__ = "access_requests"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    case_number: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    jira_ticket_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    jira_ticket_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    request_type: Mapped[str] = mapped_column(String(50), default="add_access")
    status: Mapped[str] = mapped_column(String(50), default="pending")
    priority: Mapped[str] = mapped_column(String(50), default="medium")
    openclaw_session_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    conversation_id: Mapped[PyUUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("conversations.id"), nullable=True)
    workflow_type: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    workflow_payload_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    draft_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    current_step: Mapped[int] = mapped_column(Integer, default=1)
    employee_email: Mapped[str] = mapped_column(String(255), index=True)
    employee_name: Mapped[str] = mapped_column(String(255), index=True)
    employee_department: Mapped[str | None] = mapped_column(String(255), nullable=True)
    employee_job_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    application: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    permission_level: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration_type: Mapped[str] = mapped_column(String(50), default="permanent")
    access_expiry: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    business_justification: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_by_email: Mapped[str] = mapped_column(String(255))
    requested_by_name: Mapped[str] = mapped_column(String(255))
    assigned_to_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    assigned_to_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    approved_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sla_breached: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    actor_email: Mapped[str] = mapped_column(String(255))
    actor_name: Mapped[str] = mapped_column(String(255), index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    resource: Mapped[str] = mapped_column(String(255), index=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="success")


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    public_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    openclaw_session_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    user_email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    intent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[PyUUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("conversations.id"), nullable=True, index=True)
    role: Mapped[str] = mapped_column(String(50))
    content: Mapped[str] = mapped_column(Text)
    case_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class WorkflowDraft(Base):
    __tablename__ = "workflow_drafts"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    workflow_type: Mapped[str] = mapped_column(String(50), index=True)
    status: Mapped[str] = mapped_column(String(50), default="draft", index=True)
    current_step: Mapped[int] = mapped_column(Integer, default=1)
    user_email: Mapped[str] = mapped_column(String(255), index=True)
    conversation_id: Mapped[PyUUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("conversations.id"), nullable=True, index=True)
    openclaw_session_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    uploaded_document_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    uploaded_document_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_fields_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    submitted_case_number: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AccessTemplate(Base):
    __tablename__ = "access_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    department: Mapped[str] = mapped_column(String(255), index=True)
    business_unit: Mapped[str] = mapped_column(String(255), index=True)
    role_keyword: Mapped[str] = mapped_column(String(255), index=True)
    license_apps: Mapped[list[str]] = mapped_column(JSON, default=list)
    additional_access: Mapped[list[str]] = mapped_column(JSON, default=list)
    security_groups: Mapped[list[str]] = mapped_column(JSON, default=list)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cost_per_user: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class DashboardBriefing(Base):
    __tablename__ = "dashboard_briefings"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    manager_upn: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    briefing_text: Mapped[str] = mapped_column(Text, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class PricingCatalog(Base):
    __tablename__ = "pricing_catalog"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    source_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    monthly_cost: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    pricing_source: Mapped[str] = mapped_column(String(50), default="unknown", nullable=False)
    confidence: Mapped[str] = mapped_column(String(50), default="low", nullable=False)
    effective_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


from app.models.access_review import AccessReviewAssignment, AccessReviewCampaign, AccessReviewItem
from app.models.soc_triage import (
    SocAlert,
    SocAlertEntity,
    SocAnalystDecision,
    SocEntityReputation,
    SocRuleStat,
    SocSimilarityEvidence,
    SocTriageRun,
)
