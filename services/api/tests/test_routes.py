"""Regression tests guarding the route surface after the main.py router split.

If a route path drifts or a router stops being wired into the app, these
assertions fail - which is exactly the safety net the Phase 2 refactor needs.
"""
from __future__ import annotations


def test_routers_expose_expected_prefixed_paths():
    from app.routers.cases import router as cases_router
    from app.routers.workflows import router as workflows_router
    from app.routers.graph_users import router as graph_users_router
    from app.routers.notifications import router as notifications_router
    from app.routers.agent import router as agent_router

    def paths(router):
        return {route.path for route in router.routes}

    assert "/api/cases" in paths(cases_router)
    assert "/api/cases/{case_number}" in paths(cases_router)
    assert "/api/approvals" in paths(cases_router)
    assert "/api/suggestions" in paths(cases_router)
    assert "/api/workflows/options" in paths(workflows_router)
    assert "/api/workflows/drafts/{draft_id}/submit" in paths(workflows_router)
    assert "/api/users/{email}/manager" in paths(graph_users_router)
    assert "/api/cost-optimization/users/{email}" in paths(graph_users_router)
    assert "/api/notifications" in paths(notifications_router)
    assert "/api/agent/message" in paths(agent_router)
    assert "/api/conversations" in paths(agent_router)


def test_app_wires_all_routers():
    from app.main import app

    paths = {route.path for route in app.routes}
    expected = {
        "/health",
        "/api/health",
        "/api/dashboard/stats",
        "/api/cases",
        "/api/approvals",
        "/api/workflows/options",
        "/api/users/{email}/manager",
        "/api/notifications",
        "/api/agent/message",
        "/api/cost/overview",
    }
    missing = expected - paths
    assert not missing, f"Missing routes after split: {missing}"
