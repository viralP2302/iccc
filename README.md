# AI Access Governance Orchestrator

AI Access Governance Orchestrator is a full-stack IAM governance prototype for source-aware access visibility, access request routing, cost optimization, access reviews, auditability, and AI-assisted workflow navigation.

The system is intentionally **human-in-the-loop**. It can collect evidence, create cases, open Jira tickets, send Teams notifications, route approvals, and explain access sources. It does **not** automatically modify Microsoft Entra ID, remove licenses, remove group memberships, remove app roles, or close security alerts.

> Within Inception42 this platform is also branded **ICCC — Infrastructure Capacity Command Centre**. "AI Access Governance Orchestrator" and "ICCC" refer to the same codebase.

## What This Project Demonstrates

Most IAM portals show users a list of apps, groups, and licenses. This project goes one step deeper: it tries to explain **how** access was granted and what the safe governance action should be.

Examples:

- Direct enterprise app assignment -> create a direct removal request.
- Group-based access -> ask the group owner to remove the user from the group.
- Microsoft license bundle -> review the license or licensing group.
- Platform/security group access -> route to the platform or group owner.

This avoids unsafe decisions such as modifying a shared group when the correct action is only to remove one user from that group.

## Architecture

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 14 App Router, React, Tailwind CSS |
| Backend | FastAPI, Python |
| Database | PostgreSQL (+ pgvector), SQLAlchemy, Alembic |
| Identity evidence | Microsoft Graph app-only integration |
| Cloud cost | Azure Cost Management + Azure Resource Manager (ARM) |
| Authentication | Microsoft Entra ID (Azure AD) SSO via NextAuth — env-gated (`AUTH_GATE_ENABLED`) |
| Assistant | OpenClaw-compatible structured agent responses (feature-flagged, V2) |
| Workflow integrations | Jira, Microsoft Teams |

## Core Modules

| Module | Route | Purpose |
| --- | --- | --- |
| Dashboard | `/dashboard` | Manager/team view with access, risk, cost, and approval signals |
| Requests | `/cases` | IAM case list and request status tracking |
| Approvals | `/approvals` | Approver queue for pending access decisions |
| Onboarding | `/onboarding` | Joiner workflow with manager routing and access selection |
| Offboarding | `/offboarding` | Leaver workflow for case-driven access removal planning |
| Add Access | `/add-access` | Existing-user access request flow |
| Remove Access | `/remove-access` | Source-aware removal request flow |
| Application Review | `/app-review` | Manager/app-owner access recertification (UAR) campaigns |
| Access Intelligence | `/access-intelligence` | Source-aware entitlement exploration and evidence |
| Cost Optimization | `/cost-optimization` | Azure infrastructure cost governance and waste detection (with per-subscription topology) |
| Audit Log | `/audit` | Timeline view of access governance events |
| AI Assistant | `/assistant` | Natural-language navigation and IAM guidance (feature-flagged, V2) |

## Implemented Capabilities

### Microsoft Graph Evidence

- User lookup and profile verification.
- Manager lookup when the manager relationship exists in Entra ID.
- Direct and transitive group evidence.
- Enterprise application and app role assignment evidence.
- Microsoft license details and license assignment source evidence.
- Tenant SKU and service-plan enrichment.
- Audit sign-in evidence for app usage where available.
- Microsoft Reports CSV parsing with UTF-8 BOM handling.

### Source-Aware Entitlement Model

The backend normalizes access into a shared entitlement-source model:

- `direct_app_assignment`
- `group_membership`
- `license_bundle`
- `directory_role`
- `platform_access`

Each entitlement can include source name, source ID, evidence, recommended action, owner hints, group owner data, member count, and whether the item is directly removable.

### Access Request Workflows

- Add Access and Remove Access are case-based workflows.
- Remove Access distinguishes direct assignments from group, license, and platform-derived access.
- Group/license/platform access can be shown with owner guidance instead of unsafe direct removal.
- Onboarding and Offboarding create workflow cases.
- Cases can be linked to Jira tickets and Teams notifications.
- Audit records are written for governance activity.

### Cost Optimization

Cost Optimization is an Azure infrastructure cost governance module. It reads from Azure Cost Management and Azure Resource Manager (ARM) to provide:

- Spend overview across subscriptions, resource groups, and services.
- Per-subscription resource topology (interactive graph of resources and relationships).
- Waste detection (e.g. idle/stopped VMs, unattached disks, unattached public IPs, orphaned snapshots).
- Cost trend and forecasting signals.
- Anomaly detection with optional Microsoft Teams alerts.

Production-safe cost behavior:

- Evidence is read-only; the module reports findings and estimated savings but never deletes or resizes resources.
- Anomaly alerting and estimated pricing are opt-in via configuration.
- No cleanup action is executed automatically — all remediation stays human-driven.

### Application Review (Access Recertification)

The Application Review module (`/app-review`) supports:

- Campaign creation.
- Manager assignments.
- Review items.
- Keep/Revoke/Escalate decisions.
- Revoke queue generation.
- Case-driven revoke execution.

### AI Assistant

The assistant is feature-flagged (V2). When enabled, it returns structured responses and can route users to major workflows:

- Dashboard
- Requests
- Approvals
- Onboarding
- Offboarding
- Add Access
- Remove Access
- Application Review
- Cost Optimization
- Audit Log

The assistant is designed to guide users to the correct workflow, not to bypass approvals.

## What Is Intentionally Out of Scope

These are not enabled by default in the current MVP:

- **SSO enforcement.** Microsoft Entra ID SSO is implemented (NextAuth `AzureADProvider`) but the route gate is off by default. Set `AUTH_GATE_ENABLED=true` to require sign-in. Full JWT/authorization hardening is still pending.
- Direct Microsoft Graph writeback.
- Automatic provisioning.
- Automatic deprovisioning.
- Automatic license removal.
- Automatic group membership removal.
- Automatic app role removal.
- Automatic Sentinel alert closure.

All access-changing actions remain approval-driven and case-based.

## Required Microsoft Graph Permissions

The Microsoft Entra App Registration should have admin consent for the read permissions required by enabled features:

- `User.Read.All`
- `Group.Read.All`
- `Directory.Read.All`
- `AuditLog.Read.All`
- `Reports.Read.All`
- `Mail.Send` only if email notifications are enabled

Write permissions such as `User.ReadWrite.All`, `Group.ReadWrite.All`, and `Directory.ReadWrite.All` are not used by the current case-only MVP unless a future approved writeback phase is added.

## Local Setup

### Prerequisites

- Docker Desktop
- Node.js 18+
- Python 3.11+
- Microsoft Entra App Registration with admin consent
- PostgreSQL, normally through `docker-compose.yml`

### Environment

Copy the example file:

```powershell
cp .env.example .env
```

Fill in local values in `.env`. Never commit `.env` or token-bearing backups.

Temporary identity placeholders until SSO is implemented:

```env
NEXT_PUBLIC_OPERATOR_EMAIL=operator@example.com
NEXT_PUBLIC_OPERATOR_NAME=Operator Name
NEXT_PUBLIC_MANAGER_UPN=manager@example.com
DEFAULT_OPERATOR_EMAIL=operator@example.com
```

Pricing/demo controls:

```env
NEXT_PUBLIC_DEMO_MODE=false
DEMO_MODE=false
ALLOW_ESTIMATED_PRICING=false
```

### Run

```powershell
docker compose up -d --build
docker compose exec -T api python -m alembic upgrade head
```

Open:

- Web app: `http://localhost:3000`
- API: `http://localhost:8000`
- Health: `http://localhost:8000/health`

## Deployment

For server/sandbox deployment (single-host Docker Compose bundling PostgreSQL, API, and Web):

- `docker-compose.prod.yml` — production/sandbox compose stack.
- `.env.sandbox.example` — minimal environment template for a deployed host.
- `deploy-sandbox.sh` — helper that installs Docker, clones the repo, prepares `.env`, and starts the stack.
- `DEPLOYMENT.md` — full deployment walkthrough and operational notes.

To require Entra ID sign-in on a deployed instance, set `AUTH_GATE_ENABLED=true` in the deployment environment.

## Development Commands

Backend syntax check:

```powershell
python -m compileall services/api/app
```

Frontend build:

```powershell
cd apps/web
npm run build
```

Restart API and web:

```powershell
docker compose up -d --build api web
```

Check containers:

```powershell
docker compose ps
```

## Useful API Checks

Health:

```powershell
Invoke-RestMethod "http://localhost:8000/health" | ConvertTo-Json -Depth 5
```

Graph diagnostics:

```powershell
Invoke-RestMethod "http://localhost:8000/api/graph/diagnostics" | ConvertTo-Json -Depth 8
```

User entitlement sources:

```powershell
Invoke-RestMethod "http://localhost:8000/api/users/user@example.com/entitlement-sources" | ConvertTo-Json -Depth 10
```

Removal options:

```powershell
Invoke-RestMethod "http://localhost:8000/api/users/user@example.com/removal-options" | ConvertTo-Json -Depth 10
```

Cost overview (Azure infrastructure spend):

```powershell
Invoke-RestMethod "http://localhost:8000/api/cost/overview" | ConvertTo-Json -Depth 10
```

Per-subscription topology:

```powershell
Invoke-RestMethod "http://localhost:8000/api/cost/subscriptions/<subscription_id>/topology" | ConvertTo-Json -Depth 10
```

## Pricing Catalog

Cost Optimization uses a configurable pricing catalog. Production deployments should use finance-approved values.

Download a template:

```powershell
Invoke-RestMethod "http://localhost:8000/api/admin/pricing/template"
```

List active pricing:

```powershell
Invoke-RestMethod "http://localhost:8000/api/admin/pricing" | ConvertTo-Json -Depth 8
```

Find unmapped resources:

```powershell
Invoke-RestMethod "http://localhost:8000/api/admin/pricing/unmapped" | ConvertTo-Json -Depth 8
```

## Jira and Teams

The platform can create Jira tickets and send Microsoft Teams notifications.

Jira settings:

```env
JIRA_BASE_URL=
JIRA_EMAIL=
JIRA_API_TOKEN=
JIRA_PROJECT_KEY=
```

Teams settings:

```env
TEAMS_GRAPH_TEAM_ID=
TEAMS_GRAPH_CHANNEL_ID=
TEAMS_GRAPH_CHANNEL_NAME=
```

Jira and Teams are tracking and notification channels. They are not used as authority to perform direct identity changes.

## Assistant Integration

The assistant uses an OpenClaw-compatible gateway:

```env
OPENCLAW_BASE_URL=http://host.docker.internal:18789
OPENCLAW_GATEWAY_TOKEN=
OPENCLAW_AGENT_ID=main
```

Assistant responses follow a structured envelope so the UI can render text, cards, risk flags, clarification questions, and safe navigation actions.

## Documentation

Useful documents:

- `docs/GRAPH_DATA_DISCOVERY_REPORT.md`
- `docs/ENTITLEMENT_MAPPING_PLAN.md`
- `docs/COST_INTELLIGENCE_IMPLEMENTATION_REPORT.md`
- `docs/PRICING_CATALOG_TEMPLATE.csv`
- `docs/iam-orchestrator-implementation-summary.html`

## Security Notes

- Never commit `.env`, client secrets, Graph tokens, Jira tokens, OpenClaw tokens, Azure keys, or tenant-specific credentials.
- Keep `.env.example` generic.
- Use app-only Graph credentials for backend reads.
- Use delegated tokens only for temporary diagnostics.
- Keep `DEMO_MODE=false` for production-facing validation.
- Keep `ALLOW_ESTIMATED_PRICING=false` unless explicitly demonstrating estimated prices.
- Do not enable writeback until approval controls, rollback, logging, and authorization are formally designed.

## Research / Evaluation Angle

This prototype can also be used as a testbed for research on:

- Source-aware IAM governance.
- Intent-to-workflow routing.
- Human-in-the-loop access control.
- Skill-augmented small language models for enterprise workflows.
- Evidence-grounded assistant behavior under safety constraints.

The strongest research framing is not "an IAM chatbot." It is:

> Evidence-grounded intent routing and source-aware entitlement reasoning for human-in-the-loop enterprise access governance.

## Status

This is an MVP/prototype with live Microsoft Graph read capability, case-driven workflows, Jira/Teams integration paths, audit visibility, Azure cost intelligence, and access recertification foundations. Microsoft Entra ID SSO is implemented and can be enabled via `AUTH_GATE_ENABLED`. It is suitable for controlled demo and evaluation. Production rollout still requires authorization hardening (JWT/RBAC enforcement), TLS/HTTPS at the edge, tenant-specific configuration review, and explicit approval before any writeback capability is added.
