"""Unit tests for Cost Management throttling resilience.

These exercise the deterministic pieces of the rate-gate + retry path without
touching Azure: a fake httpx client returns a scripted sequence of responses so
we can assert that 429s are honored, retried, and ultimately surfaced as a
distinct CostManagementThrottled signal instead of silent zeros.
"""

import time

import pytest

from app.services import azure_cost_service as acs
from app.services.azure_cost_service import (
    CostManagementThrottled,
    _CostRateGate,
    _parse_retry_after,
)


def test_parse_retry_after_honors_header_and_falls_back():
    assert _parse_retry_after("60", 1) == 60.0
    assert _parse_retry_after("0.5", 1) == 1.0  # floored to 1s
    assert _parse_retry_after(None, 3) == 6.0  # 2 * attempt
    assert _parse_retry_after("garbage", 2) == 4.0


def test_rate_gate_enforces_min_interval():
    gate = _CostRateGate(min_interval=0.05)
    start = time.monotonic()
    gate.acquire()
    gate.acquire()
    gate.acquire()
    elapsed = time.monotonic() - start
    # Three acquisitions with a 50ms gate => at least ~100ms of spacing.
    assert elapsed >= 0.09


def test_rate_gate_penalize_pushes_cooldown():
    gate = _CostRateGate(min_interval=0.0)
    gate.penalize(0.1)
    start = time.monotonic()
    gate.acquire()
    assert time.monotonic() - start >= 0.08


class _FakeResponse:
    def __init__(self, status_code, *, json_body=None, headers=None):
        self.status_code = status_code
        self._json = json_body or {}
        self.headers = headers or {}

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeClient:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, *args, **kwargs):
        self.calls += 1
        return self._responses.pop(0)


@pytest.fixture(autouse=True)
def _fast_and_quiet(monkeypatch):
    # No real waiting and no shared-state interference between tests.
    monkeypatch.setattr(acs.settings, "cost_api_min_interval_seconds", 0.0)
    monkeypatch.setattr(acs.settings, "cost_api_max_retry_wait_seconds", 0.0)
    monkeypatch.setattr(acs, "_cost_gate", _CostRateGate(min_interval=0.0))
    monkeypatch.setattr(acs.time, "sleep", lambda *_: None)
    monkeypatch.setattr(acs, "_management_headers", lambda token: {"Authorization": f"Bearer {token}"})


def test_cost_post_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr(acs.settings, "cost_query_max_attempts", 4)
    client = _FakeClient([
        _FakeResponse(429, headers={"Retry-After": "0"}),
        _FakeResponse(429, headers={"Retry-After": "0"}),
        _FakeResponse(200, json_body={"properties": {"rows": [["ok"]]}}),
    ])
    monkeypatch.setattr(acs.httpx, "Client", lambda *a, **k: client)

    out = acs._cost_post("https://example/query", "tok", {})
    assert out == {"properties": {"rows": [["ok"]]}}
    assert client.calls == 3


def test_cost_post_exhausts_budget_raises_throttled(monkeypatch):
    monkeypatch.setattr(acs.settings, "cost_query_max_attempts", 3)
    client = _FakeClient([_FakeResponse(429, headers={"Retry-After": "0"}) for _ in range(3)])
    monkeypatch.setattr(acs.httpx, "Client", lambda *a, **k: client)

    with pytest.raises(CostManagementThrottled):
        acs._cost_post("https://example/query", "tok", {})
    assert client.calls == 3


def test_get_resource_costs_propagates_throttle(monkeypatch):
    monkeypatch.setattr(acs.settings, "cost_query_max_attempts", 1)
    client = _FakeClient([_FakeResponse(429, headers={"Retry-After": "0"})])
    monkeypatch.setattr(acs.httpx, "Client", lambda *a, **k: client)
    monkeypatch.setattr(acs, "get_azure_mgmt_token", lambda: "tok")

    # A throttle must raise (so the sync preserves last-good), not return [].
    with pytest.raises(CostManagementThrottled):
        acs.get_resource_costs("sub-1", "2026-06-01", "2026-06-27", token="tok")


def test_get_resource_cost_returns_none_on_throttle(monkeypatch):
    monkeypatch.setattr(acs.settings, "cost_query_max_attempts", 1)
    client = _FakeClient([_FakeResponse(429, headers={"Retry-After": "0"})])
    monkeypatch.setattr(acs.httpx, "Client", lambda *a, **k: client)

    result = acs.get_resource_cost("sub-1", "/subscriptions/sub-1/x", "2026-06-01", "2026-06-27", token="tok")
    assert result is None
