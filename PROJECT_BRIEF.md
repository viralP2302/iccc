# IAM Governance Orchestrator

## Product Goal

Build an IAM lifecycle and governance command center that turns conversational IAM requests into durable, auditable workflows.

An OpenClaw-compatible assistant is the intake and guidance layer. This product owns orchestration, workflow state, validation, approvals, dashboard visibility, evidence, notifications, and audit.

## Core Architecture

- OpenClaw-compatible assistant: conversational intake, session continuity, missing-field questions, file intake triggers, and agent/tool calls.
- IAM Orchestrator API: workflow brain for cases, requests, state transitions, validation, approvals, assignments, evidence collection, and next actions.
- PostgreSQL: source of truth for cases, requests, fields, sessions, evidence, events, audit, approvals, and notifications.
- Dashboard: operational command center for request inbox, request detail, approvals, access intelligence, evidence, agent panel, and audit report.
- Microsoft Graph: evidence source for users, groups, managers, licenses, and related identity/access data.

## First Vertical Slice

Scenario: `Onboard Ram Narayan as Intern`.

Required behavior:

1. OpenClaw-like payload calls `POST /api/orchestrator/intake`.
2. Orchestrator creates a draft case immediately.
3. Source channel and source session ID are stored.
4. Missing fields are computed and returned with a dashboard URL.
5. Dashboard route `/cases/{case_number}` shows current status, owner, timeline, fields, missing fields, agent panel, approvals, and audit log.
6. Agent/dashboard can update fields.
7. When required onboarding fields are complete, status moves to `READY_FOR_APPROVAL`.
8. Intern access recommendation is generated.
9. Approval task can be approved or rejected with comments.
10. Provisioning is simulated first, then verification and audit report complete the workflow.

## Non-Negotiables

- Do not build only a chatbot.
- Do not make OpenClaw the product dashboard or source of truth.
- Do not wait for all mandatory fields before creating a case.
- Do not create separate workflow logic per channel.
- Do not expose request data just because someone has a shared link.
- Do not perform live provisioning until auth, approvals, and audit are validated.

## Suggested Initial Stack

- Frontend: Next.js, TypeScript, Tailwind CSS, shadcn/ui style components.
- Backend: FastAPI, SQLAlchemy, Pydantic.
- Database: PostgreSQL.
- Local orchestration: Docker Compose.
- Auth target: Microsoft Entra ID / OIDC.
- Provisioning: simulated for the first product demo.

## First Build Phases

1. Repo scaffold: `apps/web`, `services/api`, `infra/docker-compose.yml`.
2. Data model and migrations: cases, requests, fields, sessions, workflow events, approvals, audit logs.
3. Orchestrator intake API: draft case creation, missing field computation, dashboard URL response.
4. Dashboard shell: inbox and request detail.
5. Agent integration surface: session mapping, contextual assistant panel, field updates, access plan generation.
6. File upload/parser stub.
7. Microsoft Graph evidence panel.
8. Approval workflow.
9. Notification simulation, then Teams integration.
10. Audit report view/export.
