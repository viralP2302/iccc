from __future__ import annotations

from datetime import datetime
from uuid import UUID as PyUUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AccessReviewCampaign(Base):
    __tablename__ = "access_review_campaigns"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(50), default="all", index=True)
    scope_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="active", index=True)
    due_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_name: Mapped[str] = mapped_column(String(255), nullable=False)
    launched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AccessReviewAssignment(Base):
    __tablename__ = "access_review_assignments"
    __table_args__ = (
        UniqueConstraint("campaign_id", "reviewer_email", name="uq_access_review_assignment_reviewer"),
    )

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    campaign_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("access_review_campaigns.id", ondelete="CASCADE"),
        index=True,
    )
    reviewer_email: Mapped[str] = mapped_column(String(255), index=True)
    reviewer_name: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(50), default="pending", index=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reminder_count: Mapped[int] = mapped_column(Integer, default=0)
    last_reminded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AccessReviewItem(Base):
    __tablename__ = "access_review_items"

    id: Mapped[PyUUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    campaign_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("access_review_campaigns.id", ondelete="CASCADE"),
        index=True,
    )
    assignment_id: Mapped[PyUUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("access_review_assignments.id", ondelete="CASCADE"),
        index=True,
    )
    source_access_request_id: Mapped[PyUUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    reviewee_email: Mapped[str] = mapped_column(String(255), index=True)
    reviewee_name: Mapped[str] = mapped_column(String(255), index=True)
    application: Mapped[str] = mapped_column(String(255), index=True)
    permission_level: Mapped[str | None] = mapped_column(String(255), nullable=True)
    access_source: Mapped[str] = mapped_column(String(100), default="access_request")
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ai_suggestion: Mapped[str] = mapped_column(String(50), default="keep", index=True)
    ai_reason: Mapped[str] = mapped_column(Text, nullable=False)
    decision: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoke_case_number: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    revoke_executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
