"""Tests for multi-tenant cost config + tenant-aware token/scope helpers.

These are pure-function tests (no Azure calls), safe to run in CI.
"""
from __future__ import annotations

from app.config import Settings
from app.services import azure_cost_service
from app.services.azure_cost_service import cost_scope_for_tenant


def _settings(**overrides) -> Settings:
    base = {
        "POSTGRES_PASSWORD": "x",
        "DATABASE_URL": "postgresql://x",
        "API_SECRET_KEY": "x",
        "IAM_SKILL_SECRET": "x",
    }
    base.update(overrides)
    return Settings(**base)


def test_cost_tenants_single_when_only_primary_configured():
    s = _settings(
        AZURE_TENANT_ID="tid-primary",
        AZURE_CLIENT_ID="cid",
        AZURE_CLIENT_SECRET="sec",
    )
    tenants = s.cost_tenants
    assert len(tenants) == 1
    assert tenants[0]["key"] == "inception"
    assert tenants[0]["tenant_id"] == "tid-primary"


def test_cost_tenants_empty_without_primary_credentials():
    # Explicitly clear the Azure creds so the ambient container env (which has
    # real AZURE_* values from .env) cannot leak in via pydantic-settings.
    cleared = _settings(
        AZURE_TENANT_ID="",
        AZURE_CLIENT_ID="",
        AZURE_CLIENT_SECRET="",
        AZURE_DEV_TENANT_ID="",
        AZURE_DEV_CLIENT_ID="",
        AZURE_DEV_CLIENT_SECRET="",
    )
    assert cleared.cost_tenants == []


def test_cost_tenants_includes_dev_only_when_fully_configured():
    # Partially configured dev tenant must NOT be included.
    partial = _settings(
        AZURE_TENANT_ID="tid-primary",
        AZURE_CLIENT_ID="cid",
        AZURE_CLIENT_SECRET="sec",
        AZURE_DEV_TENANT_ID="tid-dev",  # missing client id/secret
    )
    assert len(partial.cost_tenants) == 1

    full = _settings(
        AZURE_TENANT_ID="tid-primary",
        AZURE_CLIENT_ID="cid",
        AZURE_CLIENT_SECRET="sec",
        AZURE_DEV_TENANT_ID="tid-dev",
        AZURE_DEV_CLIENT_ID="dev-cid",
        AZURE_DEV_CLIENT_SECRET="dev-sec",
    )
    tenants = full.cost_tenants
    assert [t["key"] for t in tenants] == ["inception", "inceptiondev"]
    assert tenants[1]["tenant_id"] == "tid-dev"
    assert tenants[1]["client_id"] == "dev-cid"


def test_cost_scope_for_tenant_uses_explicit_scope_then_falls_back_to_root_mg():
    explicit = cost_scope_for_tenant({"tenant_id": "tid", "scope": "/providers/Microsoft.Management/managementGroups/mg-x/"})
    assert explicit == "providers/Microsoft.Management/managementGroups/mg-x"

    derived = cost_scope_for_tenant({"tenant_id": "tid-dev", "scope": None})
    assert derived == "providers/Microsoft.Management/managementGroups/tid-dev"

    assert cost_scope_for_tenant({"tenant_id": None, "scope": None}) is None


def test_get_mgmt_token_for_tenant_caches_non_primary(monkeypatch):
    calls: list[tuple[str, str, str, str]] = []

    def _fake_request(tenant_id, client_id, client_secret, scope):
        calls.append((tenant_id, client_id, client_secret, scope))
        # far-future expiry so the cache is considered valid
        from datetime import datetime, timedelta, timezone

        return "tok-dev", datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)

    monkeypatch.setattr(azure_cost_service, "_request_token", _fake_request)
    azure_cost_service._TENANT_MGMT_TOKENS.clear()

    tenant = {
        "key": "inceptiondev",
        "tenant_id": "tid-dev",
        "client_id": "dev-cid",
        "client_secret": "dev-sec",
    }
    first = azure_cost_service.get_mgmt_token_for_tenant(tenant)
    second = azure_cost_service.get_mgmt_token_for_tenant(tenant)
    assert first == second == "tok-dev"
    # Token acquired once, then served from cache.
    assert len(calls) == 1
