"""Tests for per-resource refresh helpers: type-aware ARM detail fetch and the
properties normalizer used by both the bulk sync and single-resource refresh."""
from __future__ import annotations

import app.services.azure_cost_service as acs
from app.services.topology_sync import _properties_for


class _FakeResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _FakeClient:
    def __init__(self, payload: dict):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, *args, **kwargs):
        return _FakeResponse(self._payload)


def _patch_http(monkeypatch, payload: dict) -> None:
    monkeypatch.setattr(acs.httpx, "Client", lambda *a, **k: _FakeClient(payload))


def test_fetch_resource_detail_disk(monkeypatch):
    _patch_http(monkeypatch, {"properties": {"diskState": "Unattached", "diskSizeGB": 128}, "managedBy": None})
    detail = acs.fetch_resource_detail("/sub/x/disks/d1", "Microsoft.Compute/disks", "tok")
    assert detail == {"disk_state": "Unattached", "managed_by": None, "size_gb": 128}


def test_fetch_resource_detail_snapshot(monkeypatch):
    _patch_http(monkeypatch, {"properties": {"timeCreated": "2026-01-01T00:00:00Z", "diskSizeGB": 64}})
    detail = acs.fetch_resource_detail("/sub/x/snap/s1", "Microsoft.Compute/snapshots", "tok")
    assert detail["size_gb"] == 64
    assert detail["time_created"] == "2026-01-01T00:00:00Z"


def test_fetch_resource_detail_public_ip_attached(monkeypatch):
    _patch_http(monkeypatch, {"properties": {"ipConfiguration": {"id": "x"}}, "sku": {"name": "Standard"}})
    detail = acs.fetch_resource_detail("/sub/x/ip/p1", "Microsoft.Network/publicIPAddresses", "tok")
    assert detail == {"attached": True, "sku": "Standard"}


def test_fetch_resource_detail_public_ip_unattached(monkeypatch):
    _patch_http(monkeypatch, {"properties": {}, "sku": {"name": "Standard"}})
    detail = acs.fetch_resource_detail("/sub/x/ip/p2", "Microsoft.Network/publicIPAddresses", "tok")
    assert detail["attached"] is False


def test_fetch_resource_detail_vm(monkeypatch):
    _patch_http(
        monkeypatch,
        {
            "properties": {
                "hardwareProfile": {"vmSize": "Standard_D2s_v3"},
                "storageProfile": {"osDisk": {"osType": "Linux"}},
                "instanceView": {"statuses": [{"code": "PowerState/running"}]},
            }
        },
    )
    detail = acs.fetch_resource_detail("/sub/x/vm/v1", "Microsoft.Compute/virtualMachines", "tok")
    assert detail == {"power_state": "Running", "vm_size": "Standard_D2s_v3", "os_type": "Linux"}


def test_fetch_resource_detail_unknown_type_returns_empty(monkeypatch):
    # No HTTP call should be needed; unknown types short-circuit.
    detail = acs.fetch_resource_detail("/sub/x/foo/f1", "Microsoft.Storage/storageAccounts", "tok")
    assert detail == {}


def test_properties_for_disk():
    info = {"disk_state": "Unattached", "managed_by": None, "size_gb": 128}
    assert _properties_for("Microsoft.Compute/disks", info) == {
        "disk_state": "Unattached",
        "managed_by": None,
        "size_gb": 128,
    }


def test_properties_for_vm_drops_power_state():
    info = {"power_state": "Running", "vm_size": "Standard_D2s_v3", "os_type": "Linux"}
    result = _properties_for("Microsoft.Compute/virtualMachines", info)
    # power_state is a first-class column, never persisted into properties.
    assert "power_state" not in result
    # VM properties carry size/OS plus the CPU trend fields (None/[] when no
    # metrics were supplied in `info`).
    assert result == {
        "vm_size": "Standard_D2s_v3",
        "os_type": "Linux",
        "cpu_avg": None,
        "cpu_max": None,
        "cpu_idle_days": None,
        "cpu_series": [],
    }


def test_properties_for_none_or_unknown():
    assert _properties_for("Microsoft.Compute/disks", None) is None
    assert _properties_for("Microsoft.Storage/storageAccounts", {"foo": "bar"}) is None
