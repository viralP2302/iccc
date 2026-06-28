"""Tests for topology waste classification and insight generation."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from app.models import AzureResource
from app.services.topology_sync import (
    WasteContext,
    _classify_waste,
    _cpu_idle_days,
    _days_idle,
    _insight_for,
    _parse_datetime,
    _project_monthly,
)


# Anchor on the last day of a month so month-to-date projection is a no-op
# (day_of_month == days_in_month), making expected savings deterministic.
NOW = datetime(2026, 1, 31, 12, 0, 0)
TODAY = date(2026, 1, 31)


def _resource(**kwargs) -> AzureResource:
    return AzureResource(id=kwargs.pop("id", "/sub/x/res/1"), name=kwargs.pop("name", "res1"), **kwargs)


def _ctx(**kwargs) -> WasteContext:
    return WasteContext(today=TODAY, now=NOW, **kwargs)


def test_orphaned_disk_unattached_flagged():
    resource = _resource(id="/sub/x/disks/d1", resource_type="Microsoft.Compute/disks", cost_mtd=20.0)
    ctx = _ctx(disk_map={resource.id.lower(): {"disk_state": "Unattached", "managed_by": None}})
    _classify_waste(resource, ctx)
    assert resource.waste_signal == "orphaned_disk"
    assert resource.waste_severity == "high"
    assert resource.monthly_saving == 20.0


def test_attached_disk_not_flagged():
    resource = _resource(id="/sub/x/disks/d2", resource_type="Microsoft.Compute/disks", cost_mtd=20.0)
    ctx = _ctx(disk_map={resource.id.lower(): {"disk_state": "Attached", "managed_by": "/sub/x/vm/v1"}})
    _classify_waste(resource, ctx)
    assert resource.waste_signal is None


def test_stopped_but_paying_vm_flagged():
    resource = _resource(id="/sub/x/vm/v1", resource_type="Microsoft.Compute/virtualMachines", cost_mtd=50.0)
    ctx = _ctx(power_states={resource.id.lower(): "Stopped"})
    _classify_waste(resource, ctx)
    assert resource.waste_signal == "stopped_but_paying"
    assert resource.waste_severity == "high"
    assert resource.monthly_saving == 50.0


def test_long_deallocated_vm_flagged():
    resource = _resource(
        id="/sub/x/vm/v2",
        resource_type="Microsoft.Compute/virtualMachines",
        cost_mtd=40.0,
        days_idle=45,
    )
    ctx = _ctx(power_states={resource.id.lower(): "Deallocated"})
    _classify_waste(resource, ctx)
    assert resource.waste_signal == "deallocated_vm"
    assert resource.waste_severity == "medium"


def test_idle_running_vm_flagged_by_cpu():
    resource = _resource(
        id="/sub/x/vm/r1",
        resource_type="Microsoft.Compute/virtualMachines",
        cost_mtd=300.0,
        cpu_avg_30d=2.0,
    )
    ctx = _ctx(power_states={resource.id.lower(): "Running"})
    _classify_waste(resource, ctx)
    assert resource.waste_signal == "idle_running_vm"
    assert resource.waste_severity == "high"
    assert resource.monthly_saving == 300.0


def test_busy_running_vm_not_flagged_even_if_idle_activity():
    # CPU is authoritative: high CPU means it is in use regardless of activity log.
    resource = _resource(
        id="/sub/x/vm/r2",
        resource_type="Microsoft.Compute/virtualMachines",
        cost_mtd=300.0,
        cpu_avg_30d=65.0,
        days_idle=90,
    )
    ctx = _ctx(power_states={resource.id.lower(): "Running"})
    _classify_waste(resource, ctx)
    assert resource.waste_signal is None


def test_idle_running_vm_flagged_when_power_unknown_but_cpu_present():
    # The power-state fetch can fail (statusOnly call errors), leaving power
    # "unknown". CPU metrics only exist for a running VM, so low CPU still flags
    # the forgotten VM even without a confirmed power state.
    resource = _resource(
        id="/sub/x/vm/r3b",
        resource_type="Microsoft.Compute/virtualMachines",
        cost_mtd=300.0,
        cpu_avg_30d=3.0,
    )
    ctx = _ctx(power_states={})  # no power state resolved
    _classify_waste(resource, ctx)
    assert resource.waste_signal == "idle_running_vm"


def test_idle_running_vm_flagged_by_activity_when_no_cpu():
    # No Monitoring Reader -> cpu is None -> fall back to activity-log idleness.
    resource = _resource(
        id="/sub/x/vm/r3",
        resource_type="Microsoft.Compute/virtualMachines",
        cost_mtd=300.0,
        cpu_avg_30d=None,
        days_idle=45,
    )
    ctx = _ctx(power_states={resource.id.lower(): "Running"})
    _classify_waste(resource, ctx)
    assert resource.waste_signal == "idle_running_vm"


def test_active_running_vm_not_flagged_without_cpu():
    resource = _resource(
        id="/sub/x/vm/r4",
        resource_type="Microsoft.Compute/virtualMachines",
        cost_mtd=300.0,
        cpu_avg_30d=None,
        days_idle=3,
    )
    ctx = _ctx(power_states={resource.id.lower(): "Running"})
    _classify_waste(resource, ctx)
    assert resource.waste_signal is None


def test_recently_deallocated_vm_not_flagged():
    resource = _resource(
        id="/sub/x/vm/v3",
        resource_type="Microsoft.Compute/virtualMachines",
        cost_mtd=0.0,
        days_idle=5,
    )
    ctx = _ctx(power_states={resource.id.lower(): "Deallocated"})
    _classify_waste(resource, ctx)
    assert resource.waste_signal is None


def test_unattached_public_ip_uses_flat_estimate_when_cost_zero():
    resource = _resource(id="/sub/x/ip/p1", resource_type="Microsoft.Network/publicIPAddresses", cost_mtd=0.0)
    ctx = _ctx(ip_map={resource.id.lower(): {"attached": False}})
    _classify_waste(resource, ctx)
    assert resource.waste_signal == "unattached_ip"
    assert resource.waste_severity == "medium"
    assert resource.monthly_saving == 3.6


def test_attached_public_ip_not_flagged():
    resource = _resource(id="/sub/x/ip/p2", resource_type="Microsoft.Network/publicIPAddresses", cost_mtd=0.0)
    ctx = _ctx(ip_map={resource.id.lower(): {"attached": True}})
    _classify_waste(resource, ctx)
    assert resource.waste_signal is None


def test_old_snapshot_flagged():
    resource = _resource(id="/sub/x/snap/s1", resource_type="Microsoft.Compute/snapshots", cost_mtd=5.0)
    created = (NOW - timedelta(days=60)).isoformat() + "Z"
    ctx = _ctx(snapshot_map={resource.id.lower(): {"time_created": created}})
    _classify_waste(resource, ctx)
    assert resource.waste_signal == "old_snapshot"
    assert resource.waste_severity == "medium"


def test_recent_snapshot_not_flagged():
    resource = _resource(id="/sub/x/snap/s2", resource_type="Microsoft.Compute/snapshots", cost_mtd=5.0)
    created = (NOW - timedelta(days=3)).isoformat() + "Z"
    ctx = _ctx(snapshot_map={resource.id.lower(): {"time_created": created}})
    _classify_waste(resource, ctx)
    assert resource.waste_signal is None


def test_cpu_idle_days_counts_recent_consecutive_below_threshold():
    # Ascending by date; the last 3 days are below 5% after a busy spike on day 4-back.
    series = [
        {"date": "2026-01-25", "cpu": 1.0},
        {"date": "2026-01-26", "cpu": 2.0},
        {"date": "2026-01-27", "cpu": 40.0},  # busy day breaks the streak
        {"date": "2026-01-28", "cpu": 1.5},
        {"date": "2026-01-29", "cpu": 2.2},
        {"date": "2026-01-30", "cpu": 0.8},
    ]
    assert _cpu_idle_days(series, 5.0) == 3


def test_cpu_idle_days_zero_when_recent_day_busy():
    series = [
        {"date": "2026-01-29", "cpu": 1.0},
        {"date": "2026-01-30", "cpu": 12.0},  # most recent day is busy
    ]
    assert _cpu_idle_days(series, 5.0) == 0


def test_cpu_idle_days_none_for_empty_series():
    assert _cpu_idle_days([], 5.0) is None
    assert _cpu_idle_days(None, 5.0) is None


def test_idle_resource_not_flagged_by_default():
    # The generic idle_resource rule is disabled by default because ARM
    # last-modified time is not a usage signal and produced false positives on
    # active infrastructure. A non-VM resource that merely hasn't changed in a
    # while must NOT be flagged.
    resource = _resource(
        id="/sub/x/sa/a1",
        resource_type="Microsoft.Storage/storageAccounts",
        cost_mtd=10.0,
        days_idle=40,
    )
    _classify_waste(resource, _ctx())
    assert resource.waste_signal is None


def test_active_resource_not_flagged():
    resource = _resource(
        id="/sub/x/sa/a2",
        resource_type="Microsoft.Storage/storageAccounts",
        cost_mtd=10.0,
        days_idle=3,
    )
    _classify_waste(resource, _ctx())
    assert resource.waste_signal is None


def test_monthly_saving_projects_partial_month():
    # Mid-month: 15 days elapsed of a 31-day month -> projected = cost / 15 * 31.
    resource = _resource(id="/sub/x/disks/d3", resource_type="Microsoft.Compute/disks", cost_mtd=100.0)
    ctx = WasteContext(
        today=date(2026, 1, 15),
        now=datetime(2026, 1, 15, 12, 0, 0),
        disk_map={resource.id.lower(): {"disk_state": "Unattached"}},
    )
    _classify_waste(resource, ctx)
    assert resource.monthly_saving == round(100.0 / 15 * 31, 2)


def test_project_monthly_zero_cost():
    assert _project_monthly(0.0, TODAY) == 0.0


def test_disabled_rule_skips_signal():
    from app.config import settings

    resource = _resource(id="/sub/x/disks/d4", resource_type="Microsoft.Compute/disks", cost_mtd=20.0)
    ctx = _ctx(disk_map={resource.id.lower(): {"disk_state": "Unattached"}})
    original = settings.waste_detect_orphaned_disks
    settings.waste_detect_orphaned_disks = False
    try:
        _classify_waste(resource, ctx)
        assert resource.waste_signal is None
    finally:
        settings.waste_detect_orphaned_disks = original


def test_insight_for_orphaned_disk():
    resource = _resource(id="/sub/x/disks/d5", resource_type="Microsoft.Compute/disks", cost_mtd=20.0)
    ctx = _ctx(disk_map={resource.id.lower(): {"disk_state": "Unattached"}})
    _classify_waste(resource, ctx)
    insight = _insight_for(resource)
    assert insight is not None
    _, action, confidence = insight
    assert action == "delete"
    assert 0 < confidence <= 1


def test_insight_for_stopped_vm_is_deallocate():
    resource = _resource(id="/sub/x/vm/v4", resource_type="Microsoft.Compute/virtualMachines", cost_mtd=50.0)
    ctx = _ctx(power_states={resource.id.lower(): "Stopped"})
    _classify_waste(resource, ctx)
    insight = _insight_for(resource)
    assert insight is not None
    assert insight[1] == "deallocate"


def test_insight_for_healthy_resource_is_none():
    resource = _resource(resource_type="Microsoft.Compute/virtualMachines", cost_mtd=0.0)
    _classify_waste(resource, _ctx())
    assert _insight_for(resource) is None


def test_days_idle():
    now = datetime(2026, 6, 26, 12, 0, 0)
    assert _days_idle(None, now) is None
    assert _days_idle(now - timedelta(days=5), now) == 5


def test_parse_datetime():
    assert _parse_datetime(None) is None
    assert _parse_datetime("not-a-date") is None
    parsed = _parse_datetime("2026-01-01T00:00:00Z")
    assert parsed is not None and parsed.year == 2026
