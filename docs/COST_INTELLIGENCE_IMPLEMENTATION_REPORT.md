# Cost Intelligence Implementation Report

## Files Changed

- `services/api/app/models/__init__.py`
- `services/api/alembic/versions/a9c7e5f4d210_add_pricing_catalog.py`
- `services/api/app/routers/pricing.py`
- `services/api/app/services/cost_intelligence_service.py`
- `services/api/app/services/graph_reports_service.py`
- `services/api/app/graph_client.py`
- `services/api/app/main.py`
- `services/api/app/schemas/__init__.py`
- `services/api/app/config.py`
- `apps/web/lib/api.ts`
- `apps/web/app/cost-optimization/page.tsx`
- `docs/PRICING_CATALOG_TEMPLATE.csv`

## Old Behavior

Cost Optimization used Graph assignment evidence, but pricing was driven by local static dictionaries such as `MONTHLY_COST_PATTERNS`, `SKU_BUNDLES`, and `STANDALONE_PRICING`. Usage evidence was mostly user-level or proxy-based, so the same last-used signal could be applied broadly across unrelated apps.

That made the page useful for demos, but not production-safe for finance or cleanup decisions.

## New Behavior

Production Cost Optimization now uses `pricing_catalog` as the authoritative pricing source. If no active pricing row matches an entitlement, the returned `monthly_cost_usd` is `null`, and savings remain `0`.

Estimated pricing is only allowed when `DEMO_MODE=true` or `ALLOW_ESTIMATED_PRICING=true`. Estimated items are labeled with `pricing_source=estimated`.

The existing endpoint remains:

```text
GET /api/cost-optimization/users/{email}?inactive_days=90
```

It now calls `services/api/app/services/cost_intelligence_service.py`.

## Graph Datasets Used

- `/users`
- `/users/{id}/licenseDetails`
- `/users/{id}?$select=assignedLicenses,licenseAssignmentStates`
- `/users/{id}/appRoleAssignments`
- `/users/{id}/memberOf`
- `/users/{id}/transitiveMemberOf`
- `/subscribedSkus`
- `/auditLogs/signIns`
- `/reports/getOffice365ActiveUserDetail(period='D90')`
- `/reports/getM365AppUserDetail(period='D90')`

Reports endpoints are parsed as CSV with UTF-8 BOM handling:

```python
response.content.decode("utf-8-sig", errors="replace")
```

## Pricing Resolution

Pricing lookup order is based on entitlement source:

- `license_bundle` -> `pricing_catalog.source_type = microsoft_sku`
- `direct_app_assignment` -> `pricing_catalog.source_type = enterprise_app`
- `group_membership` / `platform_access` -> `pricing_catalog.source_type = group_based_access`

Matching uses `source_id` when present, otherwise `source_name`.

## Usage Resolution

Usage is item-level:

1. Microsoft 365 Reports service-specific activity for Microsoft workloads.
2. Entra audit sign-in evidence for enterprise apps.
3. No production savings from weak or unavailable evidence.

The UI labels evidence as:

- Finance Approved
- Estimated
- Unpriced
- M365 Report
- Entra Sign-In
- Usage Unknown

## Recommendation Safety

The service only marks an item as `Inactive Candidate` when:

- usage source is `m365_report` or `entra_signin`
- last-used evidence exists
- days inactive is beyond threshold
- price exists
- pricing is finance-approved, or estimated pricing is explicitly enabled

The system does not perform Graph writeback. It does not remove licenses, groups, app roles, or memberships.

## Sample Redacted Response

```json
{
  "profile": {
    "id": "REDACTED",
    "display_name": "Redacted User",
    "email": "user@example.com",
    "job_title": "Redacted",
    "department": "Redacted"
  },
  "summary": {
    "monthly_cost_total": 42.0,
    "potential_monthly_savings": 21.0,
    "potential_annual_savings": 252.0,
    "inactive_app_count": 1,
    "assigned_app_count": 12,
    "warnings": [],
    "optimization_priority": "Low",
    "usage_signal": "item_level",
    "priced_assignment_count": 2,
    "unpriced_assignment_count": 10,
    "finance_approved_monthly_total": 42.0,
    "estimated_monthly_total": 0.0,
    "unknown_monthly_total": null,
    "usage_verified_count": 3,
    "usage_unknown_count": 9,
    "report_period": "D90",
    "data_freshness_at": "2026-06-19T00:00:00+00:00"
  },
  "apps": [
    {
      "app": "Redacted Enterprise App",
      "source_type": "direct_app_assignment",
      "assignment_type": "direct",
      "monthly_cost_usd": 21.0,
      "pricing_source": "finance_approved",
      "pricing_confidence": "high",
      "usage_source": "entra_signin",
      "usage_confidence": "high",
      "status": "Inactive Candidate",
      "cleanup_route": "app_owner_review",
      "can_estimate_savings": true,
      "is_finance_approved_price": true
    }
  ]
}
```

## Remaining Unknowns / Blockers

- Finance must fill `pricing_catalog` for real SKUs, enterprise apps, and group-based access.
- Some apps may not appear in Entra sign-in logs with names that match enterprise app assignments.
- Vendor-native usage still requires vendor APIs for systems like Jira, GitHub, Salesforce, ServiceNow, and Slack.
- Group-based app access can be priced only after the organization agrees on whether the group represents a priced entitlement.
- M365 report column availability can vary by tenant/license/report version.

## Safe vs Not Safe

Safe:

- Show assigned access evidence.
- Show finance-approved monthly cost.
- Show usage evidence source.
- Recommend review paths.
- Create case-only cleanup requests.

Not safe:

- Auto-remove access.
- Calculate savings from missing usage evidence.
- Calculate production cost from hardcoded estimates.
- Treat user-level sign-in as proof an individual app is unused.
