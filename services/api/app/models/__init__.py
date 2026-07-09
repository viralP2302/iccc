from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID as PyUUID, uuid4

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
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
    # Which product area emitted this event (e.g. "requests", "approvals",
    # "application_review", "scheduled_review", "security_checklist",
    # "cost_optimization", "assistant", "system"). Surfaced in the Audit UI.
    source: Mapped[str] = mapped_column(String(50), default="system", index=True)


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


class SubscriptionRegistry(Base):
    __tablename__ = "subscription_registry"

    subscription_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Which Azure tenant this subscription belongs to (multi-tenant cost). Server
    # default keeps every existing row + insert on the primary tenant.
    tenant_key: Mapped[str] = mapped_column(String(64), nullable=False, server_default="inception", index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    product_group: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    environment: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    is_tagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    state_changed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    disabled_since_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    cost_forecast_eom: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    forecast_method: Mapped[str | None] = mapped_column(String, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    potential_savings_usd: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    waste_resource_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    waste_analyzed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    # Last per-resource cost fetch outcome: 'ok' | 'throttled' | 'stale' | 'error'.
    # Lets the UI distinguish "really $0" from "we got rate-limited, this is
    # stale" instead of silently showing zeros.
    cost_fetch_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # When per-resource costs were last successfully refreshed from Cost
    # Management (drives the cost cache TTL and the "costs as of" banner).
    cost_fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    # EA/MCA enrollment-account owner reported by Cost Management (the person the
    # subscription is billed under). Surfaced in the UI as an actionable contact
    # when no explicit owner has been tagged.
    enrollment_account_name: Mapped[str | None] = mapped_column(String(255), nullable=True)


class SubscriptionCostHistory(Base):
    __tablename__ = "subscription_cost_history"
    __table_args__ = (
        UniqueConstraint("subscription_id", "snapshot_date", name="uq_subscription_cost_history_subscription_snapshot"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subscription_id: Mapped[str] = mapped_column(String(64), ForeignKey("subscription_registry.subscription_id"), nullable=False, index=True)
    cost_usd: Mapped[float] = mapped_column(Numeric(14, 4), default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    billing_period: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class SubscriptionTag(Base):
    __tablename__ = "subscription_tags"

    subscription_id: Mapped[str] = mapped_column(String(64), ForeignKey("subscription_registry.subscription_id"), primary_key=True)
    product_group: Mapped[str] = mapped_column(String(100), nullable=False)
    environment: Mapped[str] = mapped_column(String(100), nullable=False)
    owner_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    tagged_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tagged_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class CostSyncLog(Base):
    __tablename__ = "cost_sync_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    subscriptions_fetched: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    new_subscriptions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="running", nullable=False, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    triggered_by: Mapped[str] = mapped_column(String(50), default="scheduler", nullable=False, index=True)


class LicenseSnapshot(Base):
    __tablename__ = "license_snapshot"
    __table_args__ = (
        UniqueConstraint("sku_id", "snapshot_date", name="uq_license_snapshot_sku_snapshot"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    sku_name: Mapped[str] = mapped_column(String(255), nullable=False)
    total_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consumed_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unused_units: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class ResourceGroup(Base):
    __tablename__ = "resource_groups"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    subscription_id: Mapped[str | None] = mapped_column(String, ForeignKey("subscription_registry.subscription_id"), index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    location: Mapped[str | None] = mapped_column(String, nullable=True)
    cost_mtd: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class AzureResource(Base):
    __tablename__ = "azure_resources"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    resource_group_id: Mapped[str | None] = mapped_column(String, ForeignKey("resource_groups.id"), nullable=True, index=True)
    subscription_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    tenant_key: Mapped[str] = mapped_column(String(64), nullable=False, server_default="inception", index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    sku: Mapped[str | None] = mapped_column(String, nullable=True)
    location: Mapped[str | None] = mapped_column(String, nullable=True)
    tags: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    properties: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    cost_mtd: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    cost_forecast: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    cpu_avg_30d: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    memory_avg_30d: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    days_idle: Mapped[int | None] = mapped_column(Integer, nullable=True)
    power_state: Mapped[str | None] = mapped_column(String, nullable=True)
    waste_signal: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    waste_severity: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    monthly_saving: Mapped[float | None] = mapped_column(Numeric(18, 4), nullable=True)
    refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class ResourceAttribution(Base):
    __tablename__ = "resource_attribution"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[str | None] = mapped_column(String, ForeignKey("azure_resources.id"), nullable=True, index=True)
    user_upn: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    user_name: Mapped[str | None] = mapped_column(String, nullable=True)
    attribution_type: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str | None] = mapped_column(String, nullable=True)
    last_action_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_action: Mapped[str | None] = mapped_column(String, nullable=True)


class ResourceInsight(Base):
    __tablename__ = "resource_insights"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[str | None] = mapped_column(String, ForeignKey("azure_resources.id"), nullable=True, index=True)
    insight_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    action: Mapped[str | None] = mapped_column(String, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric(3, 2), nullable=True)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CostFact(Base):
    """Generic time-stamped cost fact for analytics.

    One row per (scope, dimension breakdown, snapshot day). This lets us build
    trends and breakdowns across any axis - subscription totals, per-service,
    per-location, per-resource-group, per-resource - without re-querying Azure.

    - ``scope_type``: ``subscription`` | ``resource_group`` | ``resource``
    - ``dimension``: ``total`` | ``service`` | ``location`` | ``resource_type``
    - ``dimension_value``: ``total`` for the rollup, otherwise the service name,
      location, etc.
    """

    __tablename__ = "cost_fact"
    __table_args__ = (
        UniqueConstraint(
            "scope_type",
            "scope_id",
            "dimension",
            "dimension_value",
            "snapshot_date",
            name="uq_cost_fact_scope_dimension_snapshot",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    scope_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    subscription_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    dimension: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    dimension_value: Mapped[str] = mapped_column(String(255), nullable=False)
    cost_usd: Mapped[float] = mapped_column(Numeric(18, 4), default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="USD", nullable=False)
    billing_period: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)


from app.models.app_review import (
    AppCatalogApp,
    AppReviewApp,
    AppReviewCampaign,
    AppReviewGroupMemberDecision,
    AppReviewItem,
    ReviewSchedule,
    ReviewScheduleApp,
    ReviewScheduleRun,
    SecurityRule,
)
