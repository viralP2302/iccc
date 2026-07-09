from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import crud, graph_client
from app.database import get_db
from app.services.cost_intelligence_service import build_user_cost_profile
from app.services.graph_sync_service import (
    get_entitlement_candidates,
    get_graph_sync_status,
    run_graph_sync_preview,
)
from app.schemas import (
    GraphManagerResponse,
    GraphUserResponse,
    UserCostOptimizationResponse,
    UserEntitlementSourcesResponse,
    UserEntitlementsResponse,
    UserRemovalOptionsResponse,
)


router = APIRouter(prefix="/api")


@router.get("/graph/user", response_model=list[GraphUserResponse], tags=["graph"])
def search_graph_user(q: str = Query(..., min_length=2), db: Session = Depends(get_db)):
    try:
        results = graph_client.search_users(q)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    for result in results:
        crud.upsert_user(db, result)

    return [GraphUserResponse.model_validate(result) for result in results]


@router.get("/graph/diagnostics", tags=["graph"])
def graph_diagnostics():
    return graph_client.run_graph_diagnostics()


@router.get("/graph/capabilities", tags=["graph"])
def graph_capabilities():
    """Which access-insight permissions the app actually has consent for.

    Drives graceful degradation in the access UIs (e.g. usage/dormancy badges
    only render when sign-in data is reachable)."""
    return graph_client.get_graph_capabilities()


@router.get("/graph/pim/probe", tags=["graph"])
def pim_probe(sample_size: int = Query(default=3, ge=1, le=10)):
    """Read-only feasibility probe for Privileged Access / PIM.

    Reports whether the app can read role definitions, active (standing + PIM-activated)
    assignments, and eligible (JIT) assignments, plus the Graph permission each needs."""
    try:
        return graph_client.probe_pim_access(sample_size=sample_size)
    except Exception as exc:  # pragma: no cover - external integration safety
        raise HTTPException(status_code=503, detail=str(exc)) from exc


_GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


@router.get("/graph/users/{user_ref}/activity", tags=["graph"])
def graph_user_activity(user_ref: str, app_id: str | None = Query(default=None)):
    """Diagnostic: full per-user activity for one user (read-only).

    Returns profile + account status, overall/app sign-ins, active directory roles, and
    PIM-eligible roles — the same payload the review drill-down uses. Accepts a user object
    id (GUID) or a userPrincipalName; a UPN is resolved to the object id because the
    role/PIM filters (principalId eq '...') require the GUID. Pass ?app_id=<appId> to also
    pull this user's sign-ins for a specific application."""
    user_id = user_ref
    if not _GUID_RE.match(user_ref):
        # Graph's /users/{key} path accepts only object-id or userPrincipalName — NOT the
        # mail alias (what Teams usually shows). Try the direct path first, then fall back
        # to a mail/UPN filter search so an email alias still resolves to the object id.
        resolved = graph_client.get_directory_user(user_ref)
        if not (resolved and resolved.get("id")):
            matches = []
            try:
                matches = graph_client.search_users(user_ref)
            except Exception:  # pragma: no cover - external integration safety
                matches = []
            ref_lower = user_ref.strip().lower()
            exact = next((m for m in matches if (m.get("email") or "").lower() == ref_lower), None)
            resolved = exact or (matches[0] if matches else None)
        if not (resolved and resolved.get("id")):
            raise HTTPException(status_code=404, detail=f"User not found: {user_ref}")
        user_id = resolved["id"]
    try:
        return graph_client.get_user_activity(user_id, app_id)
    except Exception as exc:  # pragma: no cover - external integration safety
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/admin/graph-sync/run", tags=["admin"])
def run_graph_sync(limit: int = Query(default=25, ge=1, le=100)):
    return run_graph_sync_preview(limit=limit)


@router.get("/admin/graph-sync/status", tags=["admin"])
def graph_sync_status():
    return get_graph_sync_status()


@router.get("/admin/entitlements", tags=["admin"])
def graph_sync_entitlements():
    return {"items": get_entitlement_candidates()}


@router.get("/admin/entitlements/candidates", tags=["admin"])
def graph_sync_entitlement_candidates():
    return {"items": get_entitlement_candidates()}


@router.get("/users/{email}/manager", response_model=GraphManagerResponse, tags=["graph"])
def get_user_manager(email: str):
    try:
        manager = graph_client.get_user_manager(email)
    except Exception:
        manager = {}

    if not manager.get("email"):
        return GraphManagerResponse(
            success=False,
            error="Manager not returned by Microsoft Graph.",
        )

    return GraphManagerResponse(
        success=True,
        display_name=manager.get("display_name"),
        email=manager.get("email"),
        job_title=manager.get("job_title"),
    )


@router.get("/users/{email}/entitlements", response_model=UserEntitlementsResponse, tags=["graph"])
def get_user_entitlements(email: str, db: Session = Depends(get_db)):
    try:
        payload = graph_client.get_user_entitlements(email)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, payload["profile"])
    return UserEntitlementsResponse.model_validate(payload)


@router.get("/users/{email}/removal-options", response_model=UserRemovalOptionsResponse, tags=["graph"])
def get_user_removal_options(email: str, db: Session = Depends(get_db)):
    try:
        payload = graph_client.get_user_removal_options(email)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, payload["profile"])
    return UserRemovalOptionsResponse.model_validate(payload)


@router.get("/users/{email}/entitlement-sources", response_model=UserEntitlementSourcesResponse, tags=["graph"])
def get_user_entitlement_sources(email: str, db: Session = Depends(get_db)):
    try:
        payload = graph_client.get_user_entitlement_sources(email)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, payload["profile"])
    return UserEntitlementSourcesResponse.model_validate(payload)


@router.get("/users/{email}/access-profile", tags=["graph"])
def get_user_access_profile(email: str, inactive_days: int = Query(30, ge=1, le=730), db: Session = Depends(get_db)):
    try:
        entitlements = graph_client.get_user_entitlements(email)
        sources = graph_client.get_user_entitlement_sources(email)
        cost = build_user_cost_profile(email, inactive_days=inactive_days, db=db)
        manager = graph_client.get_user_manager(email)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, entitlements["profile"])
    return {
        "profile": entitlements.get("profile"),
        "manager": manager or None,
        "summary": entitlements.get("evidence_summary"),
        "entitlements": sources.get("entitlements", []),
        "cost_summary": cost.get("summary", {}),
        "warnings": list(dict.fromkeys((entitlements.get("evidence_summary") or {}).get("warnings") or [])),
    }


@router.get("/cost-optimization/users/{email}", response_model=UserCostOptimizationResponse, tags=["cost-optimization"])
def get_user_cost_optimization(email: str, inactive_days: int = Query(30, ge=1, le=730), db: Session = Depends(get_db)):
    try:
        payload = build_user_cost_profile(email, inactive_days=inactive_days, db=db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    crud.upsert_user(db, payload["profile"])
    return UserCostOptimizationResponse.model_validate(payload)
