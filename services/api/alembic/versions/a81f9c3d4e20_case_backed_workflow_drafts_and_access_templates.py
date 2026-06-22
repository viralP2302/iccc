"""move workflow drafts into access requests and add access templates

Revision ID: a81f9c3d4e20
Revises: f2b1a5c9d001
Create Date: 2026-06-06 09:00:00.000000

"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Sequence, Union
from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.sql import table, column
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "a81f9c3d4e20"
down_revision: Union[str, None] = "f2b1a5c9d001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


ACCESS_TEMPLATE_SEED = [
    {
        "department": "Engineering",
        "business_unit": "Platform & Infrastructure",
        "role_keyword": "Senior Software Engineer",
        "license_apps": ["Microsoft 365 E3", "GitHub Enterprise", "Jira", "Confluence"],
        "additional_access": ["AWS Dev (rw)", "Datadog viewer", "VPN", "Azure DevOps contributor"],
        "security_groups": ["sg-engineering-general", "sg-platform-team", "sg-vpn-users"],
        "notes": "Typically needs AWS access on Day 1.",
        "cost_per_user": None,
    },
    {
        "department": "Engineering",
        "business_unit": "Any",
        "role_keyword": "Intern",
        "license_apps": ["Microsoft 365 E3", "GitHub (read-only)", "Jira"],
        "additional_access": ["VPN", "Confluence (view)"],
        "security_groups": ["sg-engineering-intern"],
        "notes": None,
        "cost_per_user": None,
    },
    {
        "department": "Marketing",
        "business_unit": "Any",
        "role_keyword": "Manager",
        "license_apps": ["Microsoft 365 E3", "Salesforce", "Slack", "Adobe Creative Cloud"],
        "additional_access": ["HubSpot", "Google Analytics"],
        "security_groups": ["sg-marketing-general", "sg-marketing-managers"],
        "notes": None,
        "cost_per_user": None,
    },
    {
        "department": "Finance",
        "business_unit": "Any",
        "role_keyword": "Analyst",
        "license_apps": ["Microsoft 365 E3", "SAP", "Power BI Pro"],
        "additional_access": ["Read-only DB access", "SharePoint Finance"],
        "security_groups": ["sg-finance-general"],
        "notes": None,
        "cost_per_user": None,
    },
    {
        "department": "HR",
        "business_unit": "Any",
        "role_keyword": "Any",
        "license_apps": ["Microsoft 365 E3", "Workday", "LinkedIn Recruiter"],
        "additional_access": ["ATS system", "HRIS read"],
        "security_groups": ["sg-hr-general"],
        "notes": None,
        "cost_per_user": None,
    },
]


def _next_case_suffix(connection) -> int:
    result = connection.execute(sa.text("SELECT case_number FROM access_requests"))
    max_suffix = 140
    for (case_number,) in result:
        try:
            suffix = int(str(case_number).split("-")[-1])
        except (TypeError, ValueError):
            continue
        max_suffix = max(max_suffix, suffix)
    return max_suffix


def _draft_priority(workflow_type: str | None) -> str:
    return "critical" if workflow_type == "offboarding" else "medium"


def _draft_request_type(workflow_type: str | None) -> str:
    return "remove_access" if workflow_type == "offboarding" else "add_access"


def _draft_sla_due(created_at: datetime | None, workflow_type: str | None) -> datetime | None:
    if created_at is None:
        return None
    if workflow_type == "offboarding":
        return created_at + timedelta(hours=4)
    return created_at + timedelta(hours=48)


def upgrade() -> None:
    op.add_column("access_requests", sa.Column("draft_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("access_requests", sa.Column("current_step", sa.Integer(), nullable=False, server_default="1"))
    op.alter_column("access_requests", "application", existing_type=sa.String(length=255), nullable=True)
    op.alter_column("access_requests", "permission_level", existing_type=sa.String(length=255), nullable=True)
    op.alter_column("access_requests", "business_justification", existing_type=sa.Text(), nullable=True)

    op.create_table(
        "access_templates",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("department", sa.String(length=255), nullable=False),
        sa.Column("business_unit", sa.String(length=255), nullable=False),
        sa.Column("role_keyword", sa.String(length=255), nullable=False),
        sa.Column("license_apps", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("additional_access", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("security_groups", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cost_per_user", sa.Numeric(10, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index(op.f("ix_access_templates_department"), "access_templates", ["department"], unique=False)
    op.create_index(op.f("ix_access_templates_business_unit"), "access_templates", ["business_unit"], unique=False)
    op.create_index(op.f("ix_access_templates_role_keyword"), "access_templates", ["role_keyword"], unique=False)

    templates = table(
        "access_templates",
        column("department", sa.String),
        column("business_unit", sa.String),
        column("role_keyword", sa.String),
        column("license_apps", postgresql.JSONB),
        column("additional_access", postgresql.JSONB),
        column("security_groups", postgresql.JSONB),
        column("notes", sa.Text),
        column("cost_per_user", sa.Numeric),
    )
    op.bulk_insert(templates, ACCESS_TEMPLATE_SEED)

    access_requests = table(
        "access_requests",
        column("id", postgresql.UUID(as_uuid=True)),
        column("case_number", sa.String),
        column("request_type", sa.String),
        column("status", sa.String),
        column("priority", sa.String),
        column("openclaw_session_id", sa.String),
        column("conversation_id", postgresql.UUID(as_uuid=True)),
        column("workflow_type", sa.String),
        column("workflow_payload_json", postgresql.JSONB),
        column("draft_payload", postgresql.JSONB),
        column("current_step", sa.Integer),
        column("employee_email", sa.String),
        column("employee_name", sa.String),
        column("employee_department", sa.String),
        column("employee_job_title", sa.String),
        column("application", sa.String),
        column("permission_level", sa.String),
        column("duration_type", sa.String),
        column("business_justification", sa.Text),
        column("requested_by_email", sa.String),
        column("requested_by_name", sa.String),
        column("sla_due_at", sa.DateTime),
        column("sla_breached", sa.Boolean),
        column("created_at", sa.DateTime),
        column("updated_at", sa.DateTime),
    )
    workflow_drafts = table(
        "workflow_drafts",
        column("id", postgresql.UUID(as_uuid=True)),
        column("workflow_type", sa.String),
        column("status", sa.String),
        column("current_step", sa.Integer),
        column("user_email", sa.String),
        column("conversation_id", postgresql.UUID(as_uuid=True)),
        column("openclaw_session_id", sa.String),
        column("payload_json", postgresql.JSONB),
        column("uploaded_document_name", sa.String),
        column("uploaded_document_text", sa.Text),
        column("extracted_fields_json", postgresql.JSONB),
        column("submitted_case_number", sa.String),
        column("created_at", sa.DateTime),
        column("updated_at", sa.DateTime),
    )

    connection = op.get_bind()
    max_suffix = _next_case_suffix(connection)
    draft_rows = connection.execute(
        sa.select(
            workflow_drafts.c.id,
            workflow_drafts.c.workflow_type,
            workflow_drafts.c.status,
            workflow_drafts.c.current_step,
            workflow_drafts.c.user_email,
            workflow_drafts.c.conversation_id,
            workflow_drafts.c.openclaw_session_id,
            workflow_drafts.c.payload_json,
            workflow_drafts.c.uploaded_document_name,
            workflow_drafts.c.uploaded_document_text,
            workflow_drafts.c.extracted_fields_json,
            workflow_drafts.c.submitted_case_number,
            workflow_drafts.c.created_at,
            workflow_drafts.c.updated_at,
        )
        .order_by(workflow_drafts.c.created_at.asc())
    ).mappings()

    for row in draft_rows:
        payload = dict(row["payload_json"] or {})
        payload["_migrated_from_workflow_draft_id"] = str(row["id"])
        if row["uploaded_document_name"]:
            payload["_uploaded_document_name"] = row["uploaded_document_name"]
        if row["uploaded_document_text"]:
            payload["_uploaded_document_text"] = row["uploaded_document_text"]
        if row["extracted_fields_json"]:
            payload["_extracted_fields_json"] = row["extracted_fields_json"]

        if row["status"] == "draft":
            max_suffix += 1
            employee_name = payload.get("full_name") or payload.get("employee_name") or "Draft request"
            employee_email = payload.get("personal_email") or payload.get("employee_email") or row["user_email"]
            requested_by_name = (row["user_email"] or "Workflow Draft").split("@")[0].replace(".", " ").title()
            connection.execute(
                access_requests.insert().values(
                    id=uuid4(),
                    case_number=f"EASYO-{max_suffix}",
                    request_type=_draft_request_type(row["workflow_type"]),
                    status="draft",
                    priority=_draft_priority(row["workflow_type"]),
                    openclaw_session_id=row["openclaw_session_id"],
                    conversation_id=row["conversation_id"],
                    workflow_type=row["workflow_type"],
                    workflow_payload_json=None,
                    draft_payload=payload,
                    current_step=row["current_step"] or 1,
                    employee_email=employee_email,
                    employee_name=employee_name,
                    employee_department=payload.get("department"),
                    employee_job_title=payload.get("job_title"),
                    application=None,
                    permission_level=None,
                    duration_type="permanent",
                    business_justification=None,
                    requested_by_email=row["user_email"],
                    requested_by_name=requested_by_name,
                    sla_due_at=_draft_sla_due(row["created_at"], row["workflow_type"]),
                    sla_breached=False,
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
            )
        elif row["status"] == "submitted" and row["submitted_case_number"]:
            connection.execute(
                access_requests.update()
                .where(access_requests.c.case_number == row["submitted_case_number"])
                .values(
                    workflow_type=sa.case(
                        (access_requests.c.workflow_type.is_(None), row["workflow_type"]),
                        else_=access_requests.c.workflow_type,
                    ),
                    workflow_payload_json=sa.case(
                        (access_requests.c.workflow_payload_json.is_(None), payload),
                        else_=access_requests.c.workflow_payload_json,
                    ),
                )
            )

    op.alter_column("access_requests", "current_step", server_default=None)


def downgrade() -> None:
    op.drop_index(op.f("ix_access_templates_role_keyword"), table_name="access_templates")
    op.drop_index(op.f("ix_access_templates_business_unit"), table_name="access_templates")
    op.drop_index(op.f("ix_access_templates_department"), table_name="access_templates")
    op.drop_table("access_templates")

    op.alter_column("access_requests", "business_justification", existing_type=sa.Text(), nullable=False)
    op.alter_column("access_requests", "permission_level", existing_type=sa.String(length=255), nullable=False)
    op.alter_column("access_requests", "application", existing_type=sa.String(length=255), nullable=False)
    op.drop_column("access_requests", "current_step")
    op.drop_column("access_requests", "draft_payload")
