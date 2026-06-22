# Entitlement Mapping Plan

Date: 2026-06-19

## Goal

Normalize Microsoft Graph data into a clean IAM product model that explains:

- what access a user has
- how the access was provisioned
- who owns or approves changes
- whether the item is safe to remove directly
- what evidence supports the recommendation

This plan is read-only first. No provisioning or deprovisioning writeback is included.

## Source Types

| Source Type | Graph Source | Meaning | Safe Action |
|---|---|---|---|
| `enterprise_app_assignment` | `/users/{id}/appRoleAssignments` | User has direct app-role access to an enterprise app | Create direct removal approval case |
| `group_based_app_access` | `/memberOf`, `/transitiveMemberOf`, `/servicePrincipals/{id}/appRoleAssignedTo` | User receives app/platform access because of group membership | Ask group owner to remove the user from the group |
| `license_direct` | `/licenseDetails`, `licenseAssignmentStates` | License assigned directly to user | Create license review approval case |
| `license_group` | `licenseAssignmentStates.assignedByGroup` | License inherited from licensing group | Ask licensing group owner to remove user from group |
| `security_group` | `/memberOf`, `/transitiveMemberOf` | Security group membership that may represent access | Ask group owner to remove user from group |
| `microsoft_365_group` | `/groups` with group type metadata | Collaboration/M365 group | Review before treating as access |
| `directory_role` | Directory role membership | Privileged tenant role | Escalate to IAM/security owner |
| `platform_access` | Classified groups/devices | VPN, VDI, Azure portal, platform access | Route to platform owner |

## Proposed MVP Tables

### `entitlement_catalog`

```text
id
display_name
application_name
description
source_type
source_id
source_name
provisioning_method
is_requestable
is_removable
is_reviewable
risk_level
owner_email
monthly_cost
metadata_json
created_at
updated_at
```

Purpose:

- tenant-wide normalized catalog of enterprise apps, licenses, groups, and platform access items
- powers Add Access requestable items
- powers Remove Access labels and safe actions
- powers Access Reviews campaigns

### `user_entitlement_snapshot`

```text
id
user_id
user_upn
entitlement_id
source_type
source_id
assignment_type
assigned_via_group_id
assigned_via_group_name
last_seen_at
last_activity_at
status
metadata_json
```

Purpose:

- latest known user access state
- lets UI load access profiles without querying every Graph endpoint live
- supports UAR and cost optimization at scale

### `graph_sync_runs`

```text
id
started_at
completed_at
status
users_count
groups_count
licenses_count
apps_count
errors_json
```

Purpose:

- audit each sync
- show data freshness
- capture Graph permission gaps safely

## Current Minimal Sync Preview

Implemented service:

```text
services/api/app/services/graph_sync_service.py
```

Implemented endpoints:

```text
POST /api/admin/graph-sync/run
GET /api/admin/graph-sync/status
GET /api/admin/entitlements
GET /api/admin/entitlements/candidates
GET /api/users/{upn}/access-profile
```

Current behavior:

- read-only
- samples users, groups, subscribed SKUs, and service principals
- creates in-memory entitlement candidates
- does not write to Graph
- does not persist database snapshots yet

Next production step:

- add the three MVP tables
- persist sync results
- deduplicate catalog entries by `source_type + source_id`
- snapshot user entitlements per sync run

## Page-by-Page Integration

### Dashboard

Use:

- Graph users count
- direct reports
- open requests from DB
- pending approvals from DB
- license cost summary from catalog/snapshots
- risky/inactive access count from sign-in evidence

Current state:

- dashboard intelligence exists
- fallback data remains for API failure

### Access Intelligence

Use:

- users with high entitlement count
- privileged groups
- stale app sign-ins
- group-based access concentration
- license assigned but no usage

Current state:

- route exists but nav is hidden
- can be rebuilt later from entitlement snapshots

### Cost Optimization

Use:

- license assignments
- app sign-in logs
- Reports API CSV usage
- monthly cost from approved pricing table
- cleanup path from entitlement source

Current state:

- Graph sign-in matching exists
- cost is estimated from local maps
- finance pricing table is still pending

### User Access Review

Use:

- `user_entitlement_snapshot`
- manager direct reports
- last activity
- source type
- safe action

Current state:

- UAR MVP exists
- deterministic suggestions exist
- campaign source should move to snapshots for production scale

### Add Access

Use:

- `entitlement_catalog`
- `is_requestable=true`
- owner/risk metadata

Current state:

- add access case flow works
- requestable catalog is not fully persisted yet

### Remove Access

Use:

- `/api/users/{upn}/access-profile`
- `user_entitlement_snapshot`
- direct app assignments selectable
- group/license/platform visible with safe action guidance

Current state:

- source-aware live Graph resolver exists
- no writeback; cases only

### Approvals

Use:

- case references to `entitlement_id`
- source type
- evidence snapshot
- manager/owner routing

Current state:

- approval page and case decision APIs exist
- richer entitlement ID linkage is future schema work

### Audit

Use:

- Graph sync run logs
- case lifecycle logs
- future provisioning dry-run/writeback logs

Current state:

- audit timeline exists from `access_requests`
- sync-run audit table is not built yet

## Safe Provisioning Rules

Current phase:

- read-only classification only
- no group delete
- no license removal
- no membership removal
- no app-role deletion
- no Sentinel writeback

Future writeback gate requirements:

- request status must be `approved`
- actor identity must be known
- dry-run must succeed
- exact target user must be shown
- exact target entitlement must be shown
- rollback note must be captured
- audit record must be written before and after action

## Permission Notes

Read discovery works with:

- `User.Read.All`
- `Group.Read.All`
- `Directory.Read.All`
- `AuditLog.Read.All`
- `Reports.Read.All`

Email notification requires:

- `Mail.Send`

Future writeback would require additional write permissions, but writeback is intentionally out of scope for this phase.

