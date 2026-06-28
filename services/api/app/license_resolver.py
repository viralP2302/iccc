from __future__ import annotations

from datetime import datetime, timezone

SKU_BUNDLES: dict[str, dict] = {
    "M365EDU_A1_STUDENT": {"display_name": "Microsoft 365 A1 for Students", "monthly_cost": 0.00},
    "M365EDU_A1_FACULTY": {"display_name": "Microsoft 365 A1 for Faculty", "monthly_cost": 0.00},
    "M365EDU_A3_STUDENT": {"display_name": "Microsoft 365 A3 for Students", "monthly_cost": 0.00},
    "M365EDU_A3_FACULTY": {"display_name": "Microsoft 365 A3 for Faculty", "monthly_cost": 0.00},
    "M365EDU_A5_STUDENT": {"display_name": "Microsoft 365 A5 for Students", "monthly_cost": 0.00},
    "M365EDU_A5_STUDENTUSEBENEFIT": {"display_name": "Microsoft 365 A5 for Students", "monthly_cost": 0.00},
    "M365EDU_A5_STUUSEBNFT": {"display_name": "Microsoft 365 A5 for Students", "monthly_cost": 0.00},
    "ENTERPRISEPREMIUM_STUDENT": {"display_name": "Microsoft 365 A5 for Students", "monthly_cost": 0.00},
    "SPE_E3": {"display_name": "Microsoft 365 E3", "monthly_cost": 36.00},
    "SPE_E5": {"display_name": "Microsoft 365 E5", "monthly_cost": 57.00},
    "ENTERPRISEPACK": {"display_name": "Office 365 E3", "monthly_cost": 23.00},
    "STANDARDPACK": {"display_name": "Office 365 E1", "monthly_cost": 10.00},
    "DEVELOPERPACK_E3": {"display_name": "Microsoft 365 E3 Developer", "monthly_cost": 0.00},
    "POWER_BI_PRO": {"display_name": "Power BI Pro", "monthly_cost": 10.00},
    "PROJECTPREMIUM": {"display_name": "Project Plan 5", "monthly_cost": 55.00},
    "VISIOCLIENT": {"display_name": "Visio Plan 2", "monthly_cost": 15.00},
    "MCOEV": {"display_name": "Teams Phone", "monthly_cost": 8.00},
    "INTUNE_A_D": {"display_name": "Microsoft Intune Device", "monthly_cost": 8.00},
    "RIGHTSMANAGEMENT": {"display_name": "Azure Information Protection P1", "monthly_cost": 2.00},
    "FLOW_FREE": {"display_name": "Power Automate Free", "monthly_cost": 0.00},
    "POWER_BI_STANDARD": {"display_name": "Power BI (free)", "monthly_cost": 0.00},
}

SERVICE_PLAN_MAP: dict[str, str] = {
    "TEAMS1": "Microsoft Teams",
    "EXCHANGE_S_ENTERPRISE": "Exchange Online",
    "SHAREPOINTENTERPRISE": "SharePoint Online",
    "ONEDRIVE_BASIC": "OneDrive",
    "OFFICESUBSCRIPTION": "Microsoft 365 Apps (Desktop)",
    "OFFICEMOBILE_SUBSCRIPTION": "Office Mobile",
    "POWERBI_PRO": "Power BI Pro",
    "INTUNE_A": "Microsoft Intune",
    "AAD_PREMIUM": "Azure AD Premium P1",
    "AAD_PREMIUM_P2": "Azure AD Premium P2",
    "PROJECTWORKMANAGEMENT": "Microsoft Planner",
    "FORMS_PLAN_E3": "Microsoft Forms",
    "STREAM_P2": "Microsoft Stream",
    "FLOW_O365_P2": "Power Automate",
    "POWERAPPS_O365_P2": "Power Apps",
    "WHITEBOARD_PLAN2": "Microsoft Whiteboard",
    "YAMMER_ENTERPRISE": "Yammer",
    "VIVA_LEARNING_SEEDED": "Viva Learning",
    "SWAY": "Sway",
    "RMS_S_ENTERPRISE": "Azure Rights Management",
}

STANDALONE_PRICING: dict[str, float] = {
    "Adobe Creative Cloud": 54.99,
    "GitHub Teams": 4.00,
    "GitHub Enterprise": 21.00,
    "Zoom": 15.99,
    "Slack Pro": 7.25,
    "Slack Business+": 12.50,
    "Salesforce": 25.00,
    "Figma": 15.00,
    "Notion": 8.00,
    "Atlassian Jira": 8.15,
    "Atlassian Confluence": 5.75,
    "Oracle": 250.00,
    "SAP": 150.00,
}

INACTIVE_DAYS_THRESHOLD = 30


class LicenseResolver:
    def resolve(
        self,
        license_details: list[dict],
        assigned_apps: list[dict],
        sign_in_activity: dict,
        app_sign_in_details: list[dict] | None = None,
    ) -> dict:
        now = datetime.now(timezone.utc)
        app_sign_in_details = app_sign_in_details or []
        bundles = []
        bundled_app_names: set[str] = set()

        for lic in license_details:
            sku = lic.get("skuPartNumber", "")
            meta = SKU_BUNDLES.get(sku)
            if not meta:
                continue
            bundle_apps = []
            for plan in lic.get("servicePlans", []):
                if plan.get("provisioningStatus") != "Success":
                    continue
                friendly = SERVICE_PLAN_MAP.get(plan.get("servicePlanName", ""))
                if not friendly:
                    continue
                last_signin, days_inactive = self._resolve_signin(
                    friendly, sign_in_activity, app_sign_in_details, now
                )
                active = days_inactive is not None and days_inactive <= INACTIVE_DAYS_THRESHOLD
                bundle_apps.append(
                    {
                        "name": friendly,
                        "last_signin": last_signin,
                        "active": active,
                        "days_inactive": days_inactive,
                    }
                )
                bundled_app_names.add(friendly)

            apps_included = len(bundle_apps)
            apps_active = sum(1 for a in bundle_apps if a["active"])
            ratio = apps_active / apps_included if apps_included else 0
            waste_signal = (
                "fully_unused" if ratio == 0 else
                "mostly_unused" if ratio < 0.2 else
                "low_usage" if ratio < 0.5 else
                "normal"
            )
            bundles.append(
                {
                    "sku": sku,
                    "display_name": meta["display_name"],
                    "monthly_cost": meta["monthly_cost"],
                    "apps_included": apps_included,
                    "apps_active": apps_active,
                    "apps_unused": apps_included - apps_active,
                    "last_active_app": next((a["name"] for a in bundle_apps if a["active"]), None),
                    "waste_signal": waste_signal,
                    "apps": bundle_apps,
                }
            )

        standalone = []
        for app in assigned_apps:
            name = app.get("displayName") or app.get("name", "")
            if not name or name in bundled_app_names:
                continue
            last_signin, days_inactive = self._resolve_signin(
                name, sign_in_activity, app_sign_in_details, now
            )
            cost = STANDALONE_PRICING.get(name, 0.0)
            is_unused = days_inactive is None or days_inactive > INACTIVE_DAYS_THRESHOLD
            waste_signal = (
                "unused_paid" if is_unused and cost > 0 else
                "unused_free" if is_unused else
                "active"
            )
            standalone.append(
                {
                    "name": name,
                    "source": app.get("source", "direct_assignment"),
                    "monthly_cost": cost,
                    "last_signin": last_signin,
                    "days_inactive": days_inactive,
                    "removable": True,
                    "waste_signal": waste_signal,
                }
            )

        reclaimable = [s for s in standalone if s["waste_signal"] == "unused_paid"]
        reclaimable_cost = sum(s["monthly_cost"] for s in reclaimable)
        real_monthly_cost = (
            sum(b["monthly_cost"] for b in bundles) +
            sum(s["monthly_cost"] for s in standalone)
        )

        if not reclaimable:
            recommendation = "No unused paid apps detected. Access looks optimised."
        else:
            names = ", ".join(s["name"] for s in reclaimable[:3])
            suffix = f" and {len(reclaimable) - 3} more" if len(reclaimable) > 3 else ""
            recommendation = (
                f"Remove {len(reclaimable)} unused app{'s' if len(reclaimable) > 1 else ''} "
                f"({names}{suffix}). Save ${reclaimable_cost:.0f}/month."
            )

        return {
            "license_bundles": bundles,
            "standalone_apps": standalone,
            "cost_summary": {
                "total_monthly_cost": round(real_monthly_cost, 2),
                "reclaimable_monthly": round(reclaimable_cost, 2),
                "reclaimable_apps": [s["name"] for s in reclaimable],
                "recommendation": recommendation,
            },
        }

    def _resolve_signin(self, app_name, sign_in_activity, app_sign_in_details, now):
        for entry in app_sign_in_details:
            if app_name.lower() in (entry.get("appDisplayName") or "").lower():
                last = entry.get("lastSignInDateTime")
                if last:
                    dt = datetime.fromisoformat(last.replace("Z", "+00:00"))
                    return last, (now - dt).days
        last = sign_in_activity.get("lastSignInDateTime")
        if last:
            dt = datetime.fromisoformat(last.replace("Z", "+00:00"))
            return last, (now - dt).days
        return None, None
