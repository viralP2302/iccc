"""Tests for Application Review Graph parsing (SSO filter, role mapping, assignment split).

These exercise the pure parsing logic in ``graph_client`` by stubbing the HTTP
helpers + token, so no network/auth is required.
"""
from __future__ import annotations

from app import graph_client


def _sp(name, sp_type="Application", sso="saml", **extra):
    row = {
        "id": f"sp-{name}",
        "appId": f"app-{name}",
        "displayName": name,
        "servicePrincipalType": sp_type,
        "preferredSingleSignOnMode": sso,
    }
    row.update(extra)
    return row


def test_sso_enabled_helper():
    assert graph_client._sso_enabled({"preferredSingleSignOnMode": "saml"}) is True
    assert graph_client._sso_enabled({"preferredSingleSignOnMode": "oidc"}) is True
    assert graph_client._sso_enabled({"preferredSingleSignOnMode": "none"}) is False
    assert graph_client._sso_enabled({"preferredSingleSignOnMode": ""}) is False
    assert graph_client._sso_enabled({}) is False


def test_app_role_map_includes_default_access():
    sp = {"appRoles": [{"id": "r1", "displayName": "Admin"}, {"id": "r2", "value": "Reader"}]}
    roles = graph_client._app_role_map(sp)
    assert roles[graph_client._DEFAULT_ACCESS_ROLE_ID] == "Default Access"
    assert roles["r1"] == "Admin"
    assert roles["r2"] == "Reader"


def test_list_enterprise_apps_sso_scope_filters_non_sso(monkeypatch):
    rows = [
        _sp("Salesforce", sso="saml"),
        _sp("LegacyApp", sso="none"),
        _sp("ManagedId", sp_type="ManagedIdentity", sso="saml"),
        {"id": "x", "servicePrincipalType": "Application"},  # no displayName -> skipped
    ]
    monkeypatch.setattr(graph_client, "get_token", lambda: "token")
    monkeypatch.setattr(graph_client, "_graph_get_all", lambda *a, **k: rows)

    sso_apps = graph_client.list_enterprise_apps(scope="sso_enabled")
    names = {a["display_name"] for a in sso_apps}
    assert names == {"Salesforce"}

    all_apps = graph_client.list_enterprise_apps(scope="all_applications")
    names_all = {a["display_name"] for a in all_apps}
    assert names_all == {"Salesforce", "LegacyApp"}  # managed identity + nameless excluded


def test_get_app_assignments_splits_users_and_groups(monkeypatch):
    rows = [
        {
            "id": "a1",
            "principalId": "u1",
            "principalDisplayName": "Alice",
            "principalType": "User",
            "appRoleId": "r1",
        },
        {
            "id": "a2",
            "principalId": "g1",
            "principalDisplayName": "Engineers",
            "principalType": "Group",
            "appRoleId": graph_client._DEFAULT_ACCESS_ROLE_ID,
        },
        {
            "id": "a3",
            "principalId": "sp1",
            "principalDisplayName": "OtherApp",
            "principalType": "ServicePrincipal",
            "appRoleId": "r1",
        },
    ]
    monkeypatch.setattr(graph_client, "get_token", lambda: "token")
    monkeypatch.setattr(graph_client, "_try_graph_get_all", lambda *a, **k: ("ok", rows, None))

    result = graph_client.get_app_assignments("sp-x", {"r1": "Admin"})
    assert result["status"] == "ok"
    assert [u["principal_display_name"] for u in result["users"]] == ["Alice"]
    assert result["users"][0]["app_role_name"] == "Admin"
    assert [g["principal_display_name"] for g in result["groups"]] == ["Engineers"]
    assert result["groups"][0]["app_role_name"] == "Default Access"
    # ServicePrincipal-to-SP assignments are ignored for review.
    assert all(u["principal_id"] != "sp1" for u in result["users"])


def test_get_app_assignments_reports_permission_failure(monkeypatch):
    monkeypatch.setattr(graph_client, "get_token", lambda: "token")
    monkeypatch.setattr(
        graph_client,
        "_try_graph_get_all",
        lambda *a, **k: ("not_accessible", [], "Authorization_RequestDenied"),
    )
    result = graph_client.get_app_assignments("sp-x", {})
    assert result["status"] == "not_accessible"
    assert result["users"] == []
    assert result["groups"] == []
