"""Tests for Remove-Access usage intelligence (last-used / dormancy / priority).

These exercise the pure annotation logic in ``_attach_removal_usage`` by stubbing
the two Graph sign-in helpers, so no network/auth is required.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import graph_client


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _option(label: str, source_type: str = "direct_app_assignment") -> dict:
    return {"id": label, "label": label, "source_type": source_type}


def test_active_item_when_recent_app_signin(monkeypatch):
    recent = (_now() - timedelta(days=3)).isoformat()
    monkeypatch.setattr(
        graph_client,
        "_get_app_sign_in_details",
        lambda *a, **k: ("ok", [{"appDisplayName": "Salesforce", "lastSignInDateTime": recent}], None),
    )
    monkeypatch.setattr(graph_client, "_get_sign_in_activity", lambda *a, **k: ("ok", _now(), None))

    options = [_option("Salesforce")]
    meta = graph_client._attach_removal_usage(options, {"id": "u1", "email": "u@x.com"}, "tok")

    assert meta["available"] is True
    assert options[0]["usage_status"] == "active"
    assert options[0]["revoke_priority"] == "low"
    assert options[0]["days_inactive"] == 3


def test_dormant_direct_app_when_audit_has_no_match(monkeypatch):
    # Audit data is available but this app never appears => no usage in window.
    monkeypatch.setattr(
        graph_client,
        "_get_app_sign_in_details",
        lambda *a, **k: ("ok", [{"appDisplayName": "Some Other App", "lastSignInDateTime": _now().isoformat()}], None),
    )
    monkeypatch.setattr(graph_client, "_get_sign_in_activity", lambda *a, **k: ("ok", _now(), None))

    options = [_option("Legacy CRM")]
    meta = graph_client._attach_removal_usage(options, {"id": "u1", "email": "u@x.com"}, "tok")

    assert meta["available"] is True
    assert meta["dormant_count"] == 1
    assert options[0]["usage_status"] == "dormant"
    assert options[0]["revoke_priority"] == "high"


def test_dormant_old_signin_is_medium_for_group(monkeypatch):
    old = (_now() - timedelta(days=200)).isoformat()
    monkeypatch.setattr(
        graph_client,
        "_get_app_sign_in_details",
        lambda *a, **k: ("ok", [{"appDisplayName": "Finance Group App", "lastSignInDateTime": old}], None),
    )
    monkeypatch.setattr(graph_client, "_get_sign_in_activity", lambda *a, **k: ("ok", _now(), None))

    options = [_option("Finance Group App", source_type="group_inherited_access")]
    graph_client._attach_removal_usage(options, {"id": "u1", "email": "u@x.com"}, "tok")

    assert options[0]["usage_status"] == "dormant"
    assert options[0]["days_inactive"] == 200
    assert options[0]["revoke_priority"] == "medium"


def test_unknown_when_no_permissions(monkeypatch):
    monkeypatch.setattr(
        graph_client,
        "_get_app_sign_in_details",
        lambda *a, **k: ("not_accessible", [], "Graph permission denied for audit sign-in logs (403)."),
    )
    monkeypatch.setattr(
        graph_client,
        "_get_sign_in_activity",
        lambda *a, **k: ("not_accessible", None, "Graph permission denied for signInActivity (403)."),
    )

    options = [_option("Salesforce")]
    meta = graph_client._attach_removal_usage(options, {"id": "u1", "email": "u@x.com"}, "tok")

    assert meta["available"] is False
    assert meta["message"]
    assert options[0]["usage_status"] == "unknown"
    assert options[0]["revoke_priority"] == "low"


def test_license_bundle_uses_account_signin_proxy(monkeypatch):
    old = _now() - timedelta(days=120)
    monkeypatch.setattr(graph_client, "_get_app_sign_in_details", lambda *a, **k: ("ok", [], None))
    monkeypatch.setattr(graph_client, "_get_sign_in_activity", lambda *a, **k: ("ok", old, None))

    options = [_option("Microsoft 365 E5", source_type="license_bundle")]
    graph_client._attach_removal_usage(options, {"id": "u1", "email": "u@x.com"}, "tok")

    assert options[0]["usage_source"] == "account_sign_in"
    assert options[0]["usage_status"] == "dormant"
    # License/group dormancy is medium (not directly removable as an app role).
    assert options[0]["revoke_priority"] == "medium"
