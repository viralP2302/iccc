"""Tests for the org-wide GPU (N-series VM) inventory.

The GPU detection + idle assessment helpers are pure and carry the real logic,
so they're tested directly. ``get_gpu_inventory`` is exercised through a tiny
fake session (AzureResource uses a Postgres-only JSONB column, so we avoid a
real SQLite table).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.models import AzureResource, SubscriptionRegistry
from app.services import azure_cost_service
from app.services.azure_cost_service import (
    _gpu_idle_assessment,
    _is_gpu_meter,
    _is_gpu_vm_size,
    fetch_org_gpu_meter_spend,
    get_gpu_inventory,
)


@pytest.mark.parametrize(
    "vm_size,expected",
    [
        ("Standard_NC80adis_H100_v5", True),
        ("Standard_NC24ads_A100_v4", True),
        ("Standard_ND96asr_v4", True),
        ("Standard_NV12s_v3", True),
        ("standard_nc6", True),  # case-insensitive
        ("Standard_D2s_v3", False),  # general purpose
        ("Standard_NP10s", False),  # NP = FPGA, not GPU
        ("Standard_E16s_v5", False),
        (None, False),
        ("", False),
    ],
)
def test_is_gpu_vm_size(vm_size, expected):
    assert _is_gpu_vm_size(vm_size) is expected


def test_idle_assessment_deallocated_is_not_billed_not_waste():
    is_idle, reason = _gpu_idle_assessment("VM deallocated", cpu_avg=0.0, waste_signal=None)
    assert is_idle is False
    assert "not billed" in reason.lower()


def test_idle_assessment_stopped_is_waste():
    is_idle, reason = _gpu_idle_assessment("VM stopped", cpu_avg=None, waste_signal=None)
    assert is_idle is True
    assert "still" in reason.lower()


def test_idle_assessment_running_low_cpu_is_waste():
    is_idle, reason = _gpu_idle_assessment("VM running", cpu_avg=2.0, waste_signal=None)
    assert is_idle is True
    assert "idle" in reason.lower()


def test_idle_assessment_running_busy_is_ok():
    is_idle, reason = _gpu_idle_assessment("VM running", cpu_avg=65.0, waste_signal=None)
    assert is_idle is False
    assert reason is None


class _FakeQuery:
    def __init__(self, rows):
        self._rows = rows

    def filter(self, *args, **kwargs):
        return self

    def all(self):
        return self._rows


class _FakeSession:
    def __init__(self, registries, resources):
        self._registries = registries
        self._resources = resources

    def query(self, model):
        if model is SubscriptionRegistry:
            return _FakeQuery(self._registries)
        if model is AzureResource:
            return _FakeQuery(self._resources)
        return _FakeQuery([])


def _vm(name, sub, size, location, cost, power="VM running", cpu=None, waste=None, rtype="microsoft.compute/virtualmachines"):
    return SimpleNamespace(
        id=f"/subs/{sub}/{name}",
        name=name,
        subscription_id=sub,
        resource_type=rtype,
        location=location,
        properties={"vm_size": size},
        cost_mtd=cost,
        cpu_avg_30d=cpu,
        days_idle=None,
        power_state=power,
        waste_signal=waste,
    )


def test_get_gpu_inventory_filters_aggregates_and_flags():
    registries = [
        SimpleNamespace(subscription_id="sub-gpu", name="Inception GPU Cluster"),
        SimpleNamespace(subscription_id="sub-dev", name="koreai-dev"),
    ]
    resources = [
        _vm("gpu-train-01", "sub-gpu", "Standard_NC80adis_H100_v5", "eastus", 82518.0, power="VM running", cpu=70.0),
        _vm("gpu-idle", "sub-dev", "Standard_NC24ads_A100_v4", "westeurope", 3200.0, power="VM stopped"),
        _vm("web-01", "sub-dev", "Standard_D2s_v3", "eastus", 50.0),  # not GPU -> excluded
    ]
    result = get_gpu_inventory(_FakeSession(registries, resources))

    assert result["gpu_vm_count"] == 2  # the general-purpose VM is excluded
    assert result["total_cost_usd"] == pytest.approx(85718.0)
    assert result["subscription_count"] == 2
    assert result["running_count"] == 1
    assert result["idle_count"] == 1
    assert result["idle_cost_usd"] == pytest.approx(3200.0)

    # Sorted by cost desc, names resolved from the registry.
    assert [i["name"] for i in result["items"]] == ["gpu-train-01", "gpu-idle"]
    assert result["items"][0]["subscription_name"] == "Inception GPU Cluster"

    # Region + subscription rollups present and sorted.
    assert result["by_region"][0]["region"] == "eastus"
    assert result["by_subscription"][0]["subscription"] == "Inception GPU Cluster"


def test_get_gpu_inventory_empty_when_no_gpu():
    registries = [SimpleNamespace(subscription_id="sub-dev", name="koreai-dev")]
    resources = [_vm("web-01", "sub-dev", "Standard_D2s_v3", "eastus", 50.0)]
    result = get_gpu_inventory(_FakeSession(registries, resources))
    assert result["gpu_vm_count"] == 0
    assert result["total_cost_usd"] == 0
    assert result["items"] == []


@pytest.mark.parametrize(
    "meter,expected",
    [
        ("NC80adisH100v5", True),  # accelerator inline, no word boundary
        ("ND96asr v4", True),
        ("NC24ads A100 v4", True),
        ("V100 GPU", True),
        ("MI300X", True),
        ("D32s v5", False),  # general purpose
        ("500 GB Commitment Tier Capacity Reservation", False),
        ("Provisioned Capacity", False),
        (None, False),
    ],
)
def test_is_gpu_meter(meter, expected):
    assert _is_gpu_meter(meter) is expected


def _meter_payload(rows):
    return {
        "properties": {
            "columns": [{"name": "Cost"}, {"name": "SubscriptionId"}, {"name": "Meter"}],
            "rows": rows,
        }
    }


def test_fetch_org_gpu_meter_spend_filters_and_aggregates(monkeypatch):
    monkeypatch.setattr(azure_cost_service, "_default_cost_management_scope", lambda: "providers/Microsoft.Management/managementGroups/root")
    rows = [
        [82518.0, "sub-gpu", "NC80adisH100v5"],
        [3200.0, "sub-gpu", "NC24ads A100 v4"],
        [60000.0, "sub-gpu", "Reserved VM Instance, NC-series"],  # reservation, no SKU token -> excluded by meter name
        [50.0, "sub-dev", "D32s v5"],  # not GPU
    ]
    monkeypatch.setattr(azure_cost_service, "_cost_post", lambda url, token, body: _meter_payload(rows))

    result = fetch_org_gpu_meter_spend("tok")
    assert result is not None
    # Only the two SKU-named GPU meters match.
    assert result["total"] == pytest.approx(85718.0)
    assert result["by_subscription"]["sub-gpu"] == pytest.approx(85718.0)
    assert "sub-dev" not in result["by_subscription"]


def test_fetch_org_gpu_meter_spend_no_scope_returns_none(monkeypatch):
    monkeypatch.setattr(azure_cost_service, "_default_cost_management_scope", lambda: None)
    assert fetch_org_gpu_meter_spend("tok") is None
