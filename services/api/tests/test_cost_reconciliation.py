"""Cost-attribution contract tests.

These lock in the rules that keep the Cost & Waste Report honest, so we never
again silently show false per-resource numbers:

1.  Per-resource spend MUST be queried on the **AmortizedCost /
    BillingMonthToDate** basis. That is the only basis that attributes
    reservation & savings-plan spend back onto the VMs that consumed it. The
    legacy ``Usage`` / calendar-month basis dropped ~70% of VM cost (it showed a
    subscription's VMs at a fraction of the real bill, e.g. $14,820 mapped vs a
    $42,944 Virtual Machines service charge).
2.  Row parsing, aggregation, sorting and zero-filtering are correct.
3.  The per-resource sum reconciles with the subscription's by-service total
    within a small, non-negative remainder (genuine subscription-level spend) -
    not the huge black hole the old basis produced.

Everything is exercised against a fake Cost Management transport, so no Azure
calls are made and the assertions are deterministic.
"""

from __future__ import annotations

from typing import Any, Callable

import pytest

from app.services import azure_cost_service as acs
from app.services.azure_cost_service import (
    _dimension_grouped_cost_query_body,
    get_resource_cost,
    get_resource_costs,
    get_subscription_service_costs,
)


def _properties(columns: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    """Shape a Cost Management query response the way Azure returns it."""
    return {"properties": {"columns": [{"name": c} for c in columns], "rows": rows}}


class _Recorder:
    """Captures every Cost Management body and returns a scripted payload."""

    def __init__(self, payload_for: Callable[[dict[str, Any]], dict[str, Any]]):
        self.bodies: list[dict[str, Any]] = []
        self._payload_for = payload_for

    def __call__(self, url: str, token: str, body: dict[str, Any]) -> dict[str, Any]:
        self.bodies.append(body)
        return self._payload_for(body)

    @property
    def last_body(self) -> dict[str, Any]:
        return self.bodies[-1]


@pytest.fixture(autouse=True)
def _stub_token(monkeypatch):
    # Never reach for a real Azure token in these unit tests.
    monkeypatch.setattr(acs, "get_azure_mgmt_token", lambda: "tok")


# ---------------------------------------------------------------------------
# Query-basis guards (the core regression we must never reintroduce)
# ---------------------------------------------------------------------------

def test_dimension_body_defaults_to_actualcost_and_supports_amortized():
    actual = _dimension_grouped_cost_query_body("ResourceId")
    assert actual["type"] == "ActualCost"
    assert actual["timeframe"] == "BillingMonthToDate"

    amortized = _dimension_grouped_cost_query_body("ResourceId", cost_type="AmortizedCost")
    assert amortized["type"] == "AmortizedCost"
    assert amortized["timeframe"] == "BillingMonthToDate"


def test_get_resource_costs_uses_amortized_billing_month(monkeypatch):
    rec = _Recorder(
        lambda body: _properties(
            ["ResourceId", "Cost", "Currency"],
            [
                ["/subscriptions/s/rg/vm-a", 100.0, "USD"],
                ["/subscriptions/s/rg/vm-b", 50.0, "USD"],
            ],
        )
    )
    monkeypatch.setattr(acs, "_cost_post", rec)

    out = get_resource_costs("sub-1")

    body = rec.last_body
    # The fix: amortized basis, billing-month-to-date, grouped by ResourceId.
    assert body["type"] == "AmortizedCost", "per-resource cost must NOT use Usage/ActualCost"
    assert body["timeframe"] == "BillingMonthToDate", "must match the headline timeframe"
    assert "timePeriod" not in body, "no custom calendar window when no range is given"
    assert body["dataset"]["grouping"] == [{"type": "Dimension", "name": "ResourceId"}]

    # Parsed into the shape the sync expects, sorted by cost desc.
    assert out == [
        {"resource_id": "/subscriptions/s/rg/vm-a", "cost_usd": 100.0},
        {"resource_id": "/subscriptions/s/rg/vm-b", "cost_usd": 50.0},
    ]


def test_get_resource_costs_drops_unmapped_rows_and_sorts(monkeypatch):
    rec = _Recorder(
        lambda body: _properties(
            ["ResourceId", "Cost"],
            [
                ["/x/small", 5.0],
                ["", 999.0],  # subscription-level charge with no ResourceId
                ["/x/big", 42000.0],
            ],
        )
    )
    monkeypatch.setattr(acs, "_cost_post", rec)

    out = get_resource_costs("sub-1")

    assert [r["resource_id"] for r in out] == ["/x/big", "/x/small"]
    assert all(r["resource_id"] for r in out), "rows without a ResourceId must be dropped"


def test_get_resource_costs_uses_custom_window_when_range_given(monkeypatch):
    rec = _Recorder(lambda body: _properties(["ResourceId", "Cost"], []))
    monkeypatch.setattr(acs, "_cost_post", rec)

    get_resource_costs("sub-1", "2026-06-01", "2026-06-15")

    body = rec.last_body
    assert body["type"] == "AmortizedCost", "explicit range must still be amortized"
    assert body["timeframe"] == "Custom"
    assert body["timePeriod"] == {
        "from": "2026-06-01T00:00:00Z",
        "to": "2026-06-15T23:59:59Z",
    }


def test_get_resource_cost_single_is_amortized_and_filtered(monkeypatch):
    rid = "/subscriptions/s/rg/vm-a"

    def payload_for(body: dict[str, Any]) -> dict[str, Any]:
        assert body["type"] == "AmortizedCost"
        assert body["timeframe"] == "BillingMonthToDate"
        assert body["dataset"]["filter"]["dimensions"] == {
            "name": "ResourceId",
            "operator": "In",
            "values": [rid],
        }
        return _properties(["ResourceId", "Cost"], [[rid, 1234.5]])

    monkeypatch.setattr(acs, "_cost_post", _Recorder(payload_for))

    assert get_resource_cost("sub-1", rid) == 1234.5


# ---------------------------------------------------------------------------
# Service breakdown parsing
# ---------------------------------------------------------------------------

def test_service_breakdown_sorts_drops_zero_and_totals(monkeypatch):
    rec = _Recorder(
        lambda body: _properties(
            ["ServiceName", "Cost", "Currency"],
            [
                ["Storage", 1342.0, "USD"],
                ["Virtual Machines", 42944.0, "USD"],
                ["Zero service", 0.0, "USD"],  # must be dropped
            ],
        )
    )
    monkeypatch.setattr(acs, "_cost_post", rec)

    out = get_subscription_service_costs("sub-1", token="tok")

    assert [s["service_name"] for s in out["services"]] == ["Virtual Machines", "Storage"]
    assert out["total_usd"] == 44286.0
    assert out["currency"] == "USD"
    assert rec.last_body["dataset"]["grouping"] == [{"type": "Dimension", "name": "ServiceName"}]


# ---------------------------------------------------------------------------
# Reconciliation invariant: the amortized fix closes the gap
# ---------------------------------------------------------------------------

def test_amortized_per_resource_reconciles_with_service_total(monkeypatch):
    """With a savings plan in play, AmortizedCost attributes VM spend to the VMs,
    so the per-resource sum lands within a small remainder of the by-service
    total - instead of the ~70% gap the old Usage basis produced."""

    def payload_for(body: dict[str, Any]) -> dict[str, Any]:
        grouping = (body["dataset"].get("grouping") or [{}])[0].get("name")
        if body["type"] == "AmortizedCost" and grouping == "ResourceId":
            # Reservation / savings-plan spend now lands on the VMs.
            return _properties(
                ["ResourceId", "Cost"],
                [
                    ["/s/rg/vm-a", 21000.0],
                    ["/s/rg/vm-b", 21000.0],
                    ["/s/rg/disk", 800.0],
                ],
            )
        if grouping == "ServiceName":
            return _properties(
                ["ServiceName", "Cost", "Currency"],
                [
                    ["Virtual Machines", 42944.0, "USD"],
                    ["Storage", 1342.0, "USD"],
                    ["Microsoft Defender for Cloud", 246.0, "USD"],
                ],
            )
        return _properties([], [])

    monkeypatch.setattr(acs, "_cost_post", _Recorder(payload_for))

    per_resource = sum(r["cost_usd"] for r in get_resource_costs("sub-1"))
    headline = get_subscription_service_costs("sub-1", token="tok")["total_usd"]

    gap = headline - per_resource
    # The remainder is genuine subscription-level spend (Defender, etc.).
    assert gap >= 0, "per-resource sum must never exceed the headline"
    assert gap / headline < 0.10, "after the amortized fix < 10% should be unattributed"


def test_zero_cost_subscription_does_not_fabricate_spend(monkeypatch):
    """A subscription with no priced rows must report nothing - never a phantom
    number."""
    monkeypatch.setattr(acs, "_cost_post", _Recorder(lambda body: _properties(["ResourceId", "Cost"], [])))

    out = get_resource_costs("sub-empty")
    assert out == []
