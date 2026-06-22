# Graph Data Discovery Report

Date: 2026-06-19

## Executive Summary

The IAM Orchestrator backend is already wired for Microsoft Graph app-only authentication through MSAL client credentials. A redirect URI is not required for this backend flow. Redirect URI configuration is only required for browser/delegated sign-in flows such as NextAuth or Graph Explorer-style interactive login.

This discovery phase is read-only. No group deletion, license removal, app-role deletion, or membership removal is performed.

## Current Auth Behavior

Code location: `services/api/app/graph_client.py`

- `get_token()` first checks `GRAPH_ACCESS_TOKEN`.
- If `GRAPH_ACCESS_TOKEN` exists, that delegated token is used first.
- If `GRAPH_ACCESS_TOKEN` is absent, the backend uses:
  - `AZURE_TENANT_ID`
  - `AZURE_CLIENT_ID`
  - `AZURE_CLIENT_SECRET`
  - MSAL `ConfidentialClientApplication`
  - Graph scope `https://graph.microsoft.com/.default`

Recommended production mode:

- Remove or leave blank `GRAPH_ACCESS_TOKEN`.
- Use app-only credentials only.
- Keep secrets in `.env` or the deployment secret store.

## Diagnostic Endpoint

New endpoint:

```text
GET /api/graph/diagnostics
```

This endpoint returns:

- whether tenant/client/secret are configured
- whether token acquisition succeeded
- which auth mode is active
- read probe status for:
  - users
  - groups
  - subscribed SKUs
  - audit sign-ins
  - service principals
  - applications
  - Office 365 active user report
  - M365 app user report

It does not return access tokens or secrets.

## Graph APIs Checked

### Users

Probe:

```text
GET /users?$select=id,displayName,userPrincipalName,mail,jobTitle,department,officeLocation,accountEnabled,createdDateTime,assignedLicenses
```

Product use:

- employee search
- user profile cards
- onboarding/offboarding context
- add/remove access target selection
- access review reviewees
- dashboard user inventory

Current app usage:

- `apps/web/app/add-access/page.tsx`
- `apps/web/app/remove-access/page.tsx`
- `apps/web/app/assistant/page.tsx`
- `services/api/app/main.py`
- `services/api/app/graph_client.py`

### Manager

Probe:

```text
GET /users/{id}/manager?$select=displayName,mail,userPrincipalName,jobTitle
```

Product use:

- manager routing for add access
- manager routing for remove access
- onboarding/offboarding approver preview
- access review manager assignment
- dashboard direct-report intelligence

Current implementation:

- `graph_client.get_user_manager()`
- `GET /api/users/{email}/manager`
- `graph_client.get_direct_reports()`
- dashboard intelligence route

### Groups

Probe:

```text
GET /groups?$select=id,displayName,description,securityEnabled,mailEnabled,groupTypes,assignedLicenses
```

User membership probes:

```text
GET /users/{id}/memberOf
GET /users/{id}/transitiveMemberOf
```

Product use:

- group-based access evidence
- platform access detection
- license assignment group detection
- owner routing hints
- remove access safety warnings

Important product rule:

Groups should not be shown as business-friendly access blindly. They should be classified into:

- possible access groups
- Microsoft 365 groups
- Teams groups
- mail distribution groups
- security groups
- license assignment groups
- system/noise groups

Suggested code location:

```text
services/api/app/graph_client.py
```

Longer-term location:

```text
services/api/app/services/entitlement_classifier.py
```

### Licenses

Tenant catalog probe:

```text
GET /subscribedSkus?$select=skuId,skuPartNumber,consumedUnits,prepaidUnits,servicePlans,capabilityStatus
```

User license probes:

```text
GET /users/{upn}/licenseDetails
GET /users/{upn}?$select=licenseAssignmentStates,assignedLicenses
```

Product use:

- Microsoft 365 license catalog
- license bundle display
- included service-plan display
- direct vs group-based license source
- cost optimization
- access review evidence

Mapping:

- `licenseAssignmentStates.assignedByGroup == null` -> direct license assignment
- `licenseAssignmentStates.assignedByGroup != null` -> group-based license assignment

Safe remove action:

- direct license -> create approval case for direct license review
- group-based license -> ask license group owner to remove user from licensing group

No license removal is implemented in this phase.

### Enterprise Applications

Tenant app probe:

```text
GET /servicePrincipals?$select=id,appId,displayName,servicePrincipalType,tags,appRoles,accountEnabled
```

Assignment probe:

```text
GET /servicePrincipals/{id}/appRoleAssignedTo
```

User assignment probe currently used:

```text
GET /users/{id}/appRoleAssignments
```

Product use:

- enterprise app catalog
- direct app role access
- group-based app access
- access reviews
- remove access case evidence

Mapping:

- direct user app role -> `enterprise_app_assignment`
- user app role -> `app_role_assignment`
- group assignment to app -> `group_based_app_access`

### Audit Sign-Ins

Probe:

```text
GET /auditLogs/signIns?$select=userPrincipalName,appDisplayName,createdDateTime,status,resourceDisplayName&$top=10
```

Product use:

- access intelligence
- last app usage
- cost optimization
- access review keep/revoke recommendations
- risk scoring

Current state:

- Backend already queries `/auditLogs/signIns`.
- Cost optimization uses app-specific sign-in matching where available.
- If no app-specific match is found, UI labels the item as review-required rather than blindly unused.

### Reports

Probes:

```text
GET /reports/getOffice365ActiveUserDetail(period='D90')
GET /reports/getM365AppUserDetail(period='D90')
```

Product use:

- inactive M365 user detection
- M365 app usage summary
- unused license detection
- cost optimization

Note:

Reports endpoints may return CSV rather than JSON. The diagnostics endpoint handles CSV headers safely.

## Mock / Demo / Fallback Areas

Known fallback areas:

- `apps/web/lib/mock-data.ts`
  - still used by some legacy/frontend fallback views.
- `apps/web/lib/viral-fixture.ts`
  - demo fallback for a specific known user pattern.
- `apps/web/app/audit/page.tsx`
  - uses fallback audit timeline if API fails.
- `apps/web/app/dashboard/page.tsx`
  - can show fallback dashboard data if API fails.
- `apps/web/app/soc-triage/page.tsx`
  - sample mode exists intentionally for Sentinel demo continuity.
- `services/api/app/graph_client.py`
  - local pricing patterns remain as fallback estimates.
- `services/api/app/orchestrator.py`
  - fallback parsing exists if OpenClaw returns non-JSON.

MVP blockers:

- Replace demo/fallback data in production paths with Graph/database-backed data.
- Keep SOC sample mode clearly labeled if retained.
- Replace estimated local license cost maps with finance-approved SKU pricing.

## What This Data Powers

Dashboard:

- active users
- direct reports
- high risk count
- pending approvals
- license/cost summary

Add Access:

- employee search
- manager routing
- future requestable entitlement catalog

Remove Access:

- user access profile
- direct app assignments
- group-based access guidance
- license cleanup guidance

Cost Optimization:

- license assignments
- sign-in activity
- estimated waste
- cleanup path

Access Reviews:

- reviewee list
- entitlement evidence
- last activity
- manager reviewer routing

Assistant:

- profile cards
- entitlement cards
- navigation actions
- evidence-backed IAM recommendations

## Run Instructions

Start API:

```powershell
cd "C:\Project\IAM_Agent 2\IAM_Agent"
docker compose up -d --build api
```

Call diagnostics:

```powershell
Invoke-RestMethod "http://localhost:8000/api/graph/diagnostics" | ConvertTo-Json -Depth 8
```

Run sync preview:

```powershell
Invoke-RestMethod -Method Post "http://localhost:8000/api/admin/graph-sync/run?limit=25" | ConvertTo-Json -Depth 8
```

Inspect entitlement candidates:

```powershell
Invoke-RestMethod "http://localhost:8000/api/admin/entitlements/candidates" | ConvertTo-Json -Depth 8
```

Inspect one user access profile:

```powershell
Invoke-RestMethod "http://localhost:8000/api/users/roopchandrareddy.mit@inceptionai.ai/access-profile" | ConvertTo-Json -Depth 10
```

