"""Contract tests for the non-default date-range overview cache.

Any range other than billing-month-to-date is served by a live, org-wide Cost
Management pull. These tests lock in the hardening that keeps that path cheap and
resilient:

1.  A live result is cached, so a second load for the same range does NOT re-hit
    Azure.
2.  ``force`` bypasses the cache and re-queries live.
3.  Different ranges (and different custom windows) get isolated cache entries.
4.  A throttle/RuntimeError falls back to the last good snapshot ("cache_stale")
    instead of failing the request.
5.  A throttle with no prior snapshot surfaces a clean 503, never a 500.

The live fetch is monkeypatched, so no Azure calls are made.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.routers import cost
from app.services.azure_cost_service import CostManagementThrottled


@pytest.fixture(autouse=True)
def _clear_cache():
    cost._RANGE_OVERVIEW_CACHE.clear()
    yield
    cost._RANGE_OVERVIEW_CACHE.clear()


def _range(value: str = "last_30_days", from_date: str | None = None, to_date: str | None = None) -> dict:
    return cost._resolve_cost_range(value, from_date, to_date)


def _make_live(counter: list[int], payload: dict | None = None):
    """A fake get_org_overview_live that records how many times it was called."""

    def _fake(token, start, end, db):
        counter.append(1)
        return payload if payload is not None else {"total_cost_usd": 100.0, "subscriptions": []}

    return _fake


def test_live_result_is_cached(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(cost, "get_azure_mgmt_token", lambda: "tok")
    monkeypatch.setattr(cost, "get_org_overview_live", _make_live(calls))

    resolved = _range("last_30_days")
    first, source_first = cost._custom_range_overview(resolved, force=False, db=None)
    second, source_second = cost._custom_range_overview(resolved, force=False, db=None)

    assert source_first == "azure_live"
    assert source_second == "cache"
    assert first == second
    # Only the first call reached Azure; the second was served from cache.
    assert len(calls) == 1


def test_force_bypasses_cache(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(cost, "get_azure_mgmt_token", lambda: "tok")
    monkeypatch.setattr(cost, "get_org_overview_live", _make_live(calls))

    resolved = _range("last_3_months")
    cost._custom_range_overview(resolved, force=False, db=None)
    _, source = cost._custom_range_overview(resolved, force=True, db=None)

    assert source == "azure_live"
    assert len(calls) == 2


def test_ranges_are_isolated(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(cost, "get_azure_mgmt_token", lambda: "tok")
    monkeypatch.setattr(cost, "get_org_overview_live", _make_live(calls))

    cost._custom_range_overview(_range("last_30_days"), force=False, db=None)
    cost._custom_range_overview(_range("last_3_months"), force=False, db=None)
    # Two distinct ranges => two distinct cache entries => two live calls.
    assert len(calls) == 2
    assert len(cost._RANGE_OVERVIEW_CACHE) == 2


def test_throttle_falls_back_to_stale_cache(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(cost, "get_azure_mgmt_token", lambda: "tok")
    good = {"total_cost_usd": 42.0, "subscriptions": []}
    monkeypatch.setattr(cost, "get_org_overview_live", _make_live(calls, payload=good))

    resolved = _range("last_30_days")
    # Prime the cache with a good snapshot.
    cost._custom_range_overview(resolved, force=False, db=None)

    def _throttle(token, start, end, db):
        raise CostManagementThrottled("429")

    monkeypatch.setattr(cost, "get_org_overview_live", _throttle)

    # A forced refresh now throttles, but we still serve the last good data.
    payload, source = cost._custom_range_overview(resolved, force=True, db=None)
    assert source == "cache_stale"
    assert payload == good


def test_runtime_error_falls_back_to_stale_cache(monkeypatch):
    monkeypatch.setattr(cost, "get_azure_mgmt_token", lambda: "tok")
    good = {"total_cost_usd": 7.0, "subscriptions": []}
    monkeypatch.setattr(cost, "get_org_overview_live", lambda *a, **k: good)

    resolved = _range("last_3_months")
    cost._custom_range_overview(resolved, force=False, db=None)

    def _boom(token, start, end, db):
        raise RuntimeError("Azure Cost Management range query failed: 429")

    monkeypatch.setattr(cost, "get_org_overview_live", _boom)
    payload, source = cost._custom_range_overview(resolved, force=True, db=None)
    assert source == "cache_stale"
    assert payload == good


def test_throttle_without_cache_raises_503(monkeypatch):
    monkeypatch.setattr(cost, "get_azure_mgmt_token", lambda: "tok")

    def _throttle(token, start, end, db):
        raise CostManagementThrottled("429")

    monkeypatch.setattr(cost, "get_org_overview_live", _throttle)

    with pytest.raises(HTTPException) as exc:
        cost._custom_range_overview(_range("last_30_days"), force=False, db=None)
    assert exc.value.status_code == 503
