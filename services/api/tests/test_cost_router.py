"""Integration tests for the cost router auth-gate and range metadata.

A minimal FastAPI app mounts only the cost router so we avoid importing the
full application graph (MCP mount, schedulers, DB startup checks) while still
exercising the real router, its secret dependency, and range handling.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import settings
from app.database import get_db
from app.routers import cost as cost_module


class _FakeQuery:
    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return None


class _FakeSession:
    def query(self, *args, **kwargs):
        return _FakeQuery()


def _fake_db():
    yield _FakeSession()


def _build_client() -> TestClient:
    app = FastAPI()
    app.include_router(cost_module.router)
    app.dependency_overrides[get_db] = _fake_db
    return TestClient(app)


def test_overview_requires_secret():
    client = _build_client()
    response = client.get("/api/cost/overview")
    assert response.status_code == 403


def test_overview_with_secret_returns_range_metadata(monkeypatch):
    overview = {
        "total_cost_usd": 1234.0,
        "enabled_count": 0,
        "disabled_count": 0,
        "untagged_count": 0,
        "subscriptions": [],
        "by_product_group": [],
        "by_environment": [],
        "waste_signals": [],
        "last_synced": datetime.utcnow().isoformat(),
        "currency": "USD",
    }
    monkeypatch.setattr(
        cost_module,
        "get_org_overview_from_db",
        lambda db, tenant_key=None: overview,
    )

    client = _build_client()
    response = client.get(
        "/api/cost/overview",
        headers={"X-IAM-Secret": settings.iam_skill_secret},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["range_label"] == "Billing month to date"
    assert body["data_source"] == "cache"
    assert body["is_custom_range"] is False
    assert body["total_cost_usd"] == 1234.0
