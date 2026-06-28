from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app import graph_client


_LAST_RUN: dict[str, Any] | None = None


def _candidate(
    *,
    display_name: str,
    source_type: str,
    source_id: str | None,
    source_name: str | None,
    provisioning_method: str,
    metadata: dict | None = None,
) -> dict:
    return {
        "display_name": display_name,
        "application_name": display_name,
        "description": None,
        "source_type": source_type,
        "source_id": source_id,
        "source_name": source_name,
        "provisioning_method": provisioning_method,
        "is_requestable": source_type in {"enterprise_app", "security_group", "license"},
        "is_removable": source_type in {"enterprise_app", "security_group", "license"},
        "is_reviewable": True,
        "risk_level": "medium" if "admin" in display_name.lower() else "low",
        "owner_email": None,
        "monthly_cost": None,
        "metadata": metadata or {},
    }


def run_graph_sync_preview(limit: int = 25) -> dict:
    started_at = datetime.now(timezone.utc)
    errors: list[dict] = []
    candidates: list[dict] = []
    counts = {
        "users_count": 0,
        "groups_count": 0,
        "licenses_count": 0,
        "apps_count": 0,
    }

    try:
        token = graph_client.get_token()
    except Exception as exc:
        payload = {
            "started_at": started_at.isoformat(),
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "status": "failed",
            "counts": counts,
            "errors": [{"scope": "auth", "message": str(exc)[:500]}],
            "candidates": [],
        }
        _set_last_run(payload)
        return payload

    probes = [
        (
            "users",
            "/users",
            {
                "$select": "id,displayName,userPrincipalName,mail,jobTitle,department,officeLocation,accountEnabled,createdDateTime,assignedLicenses",
                "$top": str(limit),
            },
        ),
        (
            "groups",
            "/groups",
            {
                "$select": "id,displayName,description,securityEnabled,mailEnabled,groupTypes,assignedLicenses",
                "$top": str(limit),
            },
        ),
        (
            "licenses",
            "/subscribedSkus",
            {"$select": "skuId,skuPartNumber,consumedUnits,prepaidUnits,servicePlans,capabilityStatus"},
        ),
        (
            "apps",
            "/servicePrincipals",
            {"$select": "id,appId,displayName,servicePrincipalType,tags,appRoles,accountEnabled", "$top": str(limit)},
        ),
    ]

    for scope, path, params in probes:
        try:
            rows = graph_client._graph_get_all(path, token, params=params)
            counts[f"{scope}_count"] = len(rows)
            if scope == "groups":
                counts["groups_count"] = len(rows)
                for row in rows:
                    display_name = row.get("displayName") or "Unnamed group"
                    if not row.get("securityEnabled") and not row.get("assignedLicenses"):
                        continue
                    candidates.append(
                        _candidate(
                            display_name=display_name,
                            source_type="security_group" if row.get("securityEnabled") else "microsoft_365_group",
                            source_id=row.get("id"),
                            source_name=display_name,
                            provisioning_method="group_membership",
                            metadata={
                                "mail_enabled": row.get("mailEnabled"),
                                "security_enabled": row.get("securityEnabled"),
                                "group_types": row.get("groupTypes") or [],
                                "assigned_licenses": row.get("assignedLicenses") or [],
                            },
                        )
                    )
            elif scope == "licenses":
                counts["licenses_count"] = len(rows)
                for row in rows:
                    display_name = row.get("skuPartNumber") or str(row.get("skuId") or "Unknown license")
                    candidates.append(
                        _candidate(
                            display_name=display_name,
                            source_type="license",
                            source_id=row.get("skuId"),
                            source_name=row.get("skuPartNumber"),
                            provisioning_method="license_assignment",
                            metadata={
                                "consumed_units": row.get("consumedUnits"),
                                "prepaid_units": row.get("prepaidUnits"),
                                "capability_status": row.get("capabilityStatus"),
                                "service_plan_count": len(row.get("servicePlans") or []),
                            },
                        )
                    )
            elif scope == "apps":
                counts["apps_count"] = len(rows)
                for row in rows:
                    display_name = row.get("displayName") or row.get("appId") or "Unnamed enterprise app"
                    candidates.append(
                        _candidate(
                            display_name=display_name,
                            source_type="enterprise_app",
                            source_id=row.get("id"),
                            source_name=display_name,
                            provisioning_method="app_role_assignment",
                            metadata={
                                "app_id": row.get("appId"),
                                "service_principal_type": row.get("servicePrincipalType"),
                                "account_enabled": row.get("accountEnabled"),
                                "app_role_count": len(row.get("appRoles") or []),
                            },
                        )
                    )
            else:
                counts["users_count"] = len(rows)
        except Exception as exc:
            errors.append({"scope": scope, "message": str(exc)[:500]})

    payload = {
        "started_at": started_at.isoformat(),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "status": "completed_with_errors" if errors else "completed",
        "counts": counts,
        "errors": errors,
        "candidates": candidates,
    }
    _set_last_run(payload)
    return payload


def _set_last_run(payload: dict) -> None:
    global _LAST_RUN
    _LAST_RUN = payload


def get_graph_sync_status() -> dict:
    if _LAST_RUN is None:
        return {"status": "not_run", "last_run": None}
    return {"status": _LAST_RUN.get("status", "unknown"), "last_run": _LAST_RUN}


def get_entitlement_candidates() -> list[dict]:
    if _LAST_RUN is None:
        return []
    return list(_LAST_RUN.get("candidates") or [])
