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

def _breakdown_payload_for(body: dict[str, Any]) -> dict[str, Any]:
    """Scripts the two queries the enriched breakdown issues: a Service->Meter
    drill-down and a ChargeType split."""
    names = [g["name"] for g in body["dataset"].get("grouping", [])]
    if names == ["ServiceName", "Meter"]:
        return _properties(
            ["ServiceName", "Meter", "Cost", "Currency"],
            [
                ["Virtual Machines", "NC80adisH100v5", 82518.0, "USD"],
                ["Virtual Machines", "D32s v5", 17482.0, "USD"],
                ["Storage", "Provisioned Capacity", 1342.0, "USD"],
                ["Zero service", "z", 0.0, "USD"],  # must be dropped
            ],
        )
    if names == ["ChargeType"]:
        return _properties(
            ["ChargeType", "Cost", "Currency"],
            [
                ["Usage", 69270.0, "USD"],
                ["Purchase", 32072.0, "USD"],
            ],
        )
    return _properties([], [])


def test_service_breakdown_builds_meter_drilldown_and_charge_split(monkeypatch):
    rec = _Recorder(_breakdown_payload_for)
    monkeypatch.setattr(acs, "_cost_post", rec)

    out = get_subscription_service_costs("sub-1", token="tok")

    # Services aggregated across meters and sorted desc; zero rows dropped.
    assert [s["service_name"] for s in out["services"]] == ["Virtual Machines", "Storage"]
    vms = out["services"][0]
    assert vms["cost_usd"] == 100000.0
    # Per-service Meter drill-down, sorted desc.
    assert [m["meter"] for m in vms["meters"]] == ["NC80adisH100v5", "D32s v5"]
    assert vms["meters"][0]["cost_usd"] == 82518.0
    # Usage vs Purchase split, sorted desc.
    assert out["charge_types"] == [
        {"charge_type": "Usage", "cost_usd": 69270.0},
        {"charge_type": "Purchase", "cost_usd": 32072.0},
    ]
    assert out["total_usd"] == 101342.0
    assert out["currency"] == "USD"
    # The drill-down query groups by exactly the two invoice dimensions.
    assert rec.bodies[0]["dataset"]["grouping"] == [
        {"type": "Dimension", "name": "ServiceName"},
        {"type": "Dimension", "name": "Meter"},
    ]


def test_charge_type_split_is_best_effort_on_non_throttle_error(monkeypatch):
    def payload_for(body: dict[str, Any]) -> dict[str, Any]:
        names = [g["name"] for g in body["dataset"].get("grouping", [])]
        if names == ["ServiceName", "Meter"]:
            return _properties(["ServiceName", "Meter", "Cost"], [["Storage", "Blob", 10.0]])
        raise RuntimeError("charge-type query failed")

    monkeypatch.setattr(acs, "_cost_post", _Recorder(payload_for))

    out = get_subscription_service_costs("sub-1", token="tok")
    # Drill-down still returned; the split is simply omitted, not fatal.
    assert out["charge_types"] == []
    assert out["total_usd"] == 10.0


def test_charge_type_throttle_propagates(monkeypatch):
    def payload_for(body: dict[str, Any]) -> dict[str, Any]:
        names = [g["name"] for g in body["dataset"].get("grouping", [])]
        if names == ["ServiceName", "Meter"]:
            return _properties(["ServiceName", "Meter", "Cost"], [["Storage", "Blob", 10.0]])
        raise acs.CostManagementThrottled("429")

    monkeypatch.setattr(acs, "_cost_post", _Recorder(payload_for))

    with pytest.raises(acs.CostManagementThrottled):
        get_subscription_service_costs("sub-1", token="tok")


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


# ---------------------------------------------------------------------------
# Enrollment-account owner lookup
# ---------------------------------------------------------------------------

def test_enrollment_accounts_parsed_and_filtered(monkeypatch):
    monkeypatch.setattr(acs, "_default_cost_management_scope", lambda: "scope")
    rec = _Recorder(
        lambda body: _properties(
            ["SubscriptionId", "EnrollmentAccountName", "Cost"],
            [
                ["sub-1", "mohamed.colmer", 100.0],
                ["sub-2", "--", 50.0],  # placeholder owner -> dropped
                ["sub-3", "", 10.0],  # empty -> dropped
                ["sub-4", "Slavko Tecljevski", 5.0],
            ],
        )
    )
    monkeypatch.setattr(acs, "_cost_post", rec)

    out = acs.fetch_subscription_enrollment_accounts("tok")

    assert out == {"sub-1": "mohamed.colmer", "sub-4": "Slavko Tecljevski"}
    assert rec.last_body["dataset"]["grouping"] == [
        {"type": "Dimension", "name": "SubscriptionId"},
        {"type": "Dimension", "name": "EnrollmentAccountName"},
    ]


def test_enrollment_accounts_best_effort_on_error(monkeypatch):
    monkeypatch.setattr(acs, "_default_cost_management_scope", lambda: "scope")

    def boom(url: str, token: str, body: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("EnrollmentAccountName not supported on MOSP")

    monkeypatch.setattr(acs, "_cost_post", boom)

    # A non-EA tenant / transient failure must yield an empty map, never raise.
    assert acs.fetch_subscription_enrollment_accounts("tok") == {}


def test_enrollment_accounts_no_scope_returns_empty(monkeypatch):
    monkeypatch.setattr(acs, "_default_cost_management_scope", lambda: None)
    assert acs.fetch_subscription_enrollment_accounts("tok") == {}


def test_zero_cost_subscription_does_not_fabricate_spend(monkeypatch):
    """A subscription with no priced rows must report nothing - never a phantom
    number."""
    monkeypatch.setattr(acs, "_cost_post", _Recorder(lambda body: _properties(["ResourceId", "Cost"], [])))

    out = get_resource_costs("sub-empty")
    assert out == []
