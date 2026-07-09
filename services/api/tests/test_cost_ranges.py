"""Tests for cost date-range resolution and Cost Management query bodies."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.routers.cost import (
    _cache_age_minutes,
    _month_start,
    _previous_month_range,
    _resolve_cost_range,
)
from app.services.azure_cost_service import _cost_query_body, _extract_cost_rows


def test_billing_month_to_date_is_not_custom():
    resolved = _resolve_cost_range("billing_month_to_date", None, None)
    today = datetime.utcnow().date()
    assert resolved["start"] == _month_start(today)
    assert resolved["end"] == today
    assert resolved["is_custom_range"] is False
    assert resolved["label"] == "Billing month to date"


def test_last_30_days_window():
    resolved = _resolve_cost_range("last_30_days", None, None)
    today = datetime.utcnow().date()
    assert resolved["start"] == today - timedelta(days=29)
    assert resolved["end"] == today
    assert resolved["is_custom_range"] is True


def test_last_full_month_window():
    resolved = _resolve_cost_range("last_full_month", None, None)
    today = datetime.utcnow().date()
    expected_start, expected_end = _previous_month_range(today)
    assert resolved["start"] == expected_start
    assert resolved["end"] == expected_end


def test_last_3_full_months_is_calendar_aligned():
    resolved = _resolve_cost_range("last_3_full_months", None, None)
    today = datetime.utcnow().date()
    _, expected_end = _previous_month_range(today)
    # Start is the first day of the calendar month 3 months back.
    year, month = today.year, today.month - 3
    while month <= 0:
        month += 12
        year -= 1
    assert resolved["start"] == date(year, month, 1)
    assert resolved["end"] == expected_end
    assert resolved["label"] == "Last 3 full months"
    assert resolved["category"] == "billing"


def test_legacy_last_3_months_alias_maps_to_full_months():
    resolved = _resolve_cost_range("last_3_months", None, None)
    assert resolved["range"] == "last_3_full_months"
    assert resolved["label"] == "Last 3 full months"


def test_range_category_billing_vs_usage():
    assert _resolve_cost_range("billing_month_to_date", None, None)["category"] == "billing"
    assert _resolve_cost_range("last_full_month", None, None)["category"] == "billing"
    assert _resolve_cost_range("last_30_days", None, None)["category"] == "usage"
    assert _resolve_cost_range("custom", "2026-01-01", "2026-01-31")["category"] == "usage"


def test_custom_range_valid():
    resolved = _resolve_cost_range("custom", "2026-01-01", "2026-01-31")
    assert resolved["start"] == date(2026, 1, 1)
    assert resolved["end"] == date(2026, 1, 31)
    assert resolved["is_custom_range"] is True


def test_custom_range_requires_dates():
    with pytest.raises(HTTPException) as exc:
        _resolve_cost_range("custom", None, "2026-01-31")
    assert exc.value.status_code == 422


def test_custom_range_start_after_end_rejected():
    with pytest.raises(HTTPException) as exc:
        _resolve_cost_range("custom", "2026-02-01", "2026-01-01")
    assert exc.value.status_code == 422


def test_future_end_date_rejected():
    future = (datetime.utcnow().date() + timedelta(days=5)).isoformat()
    with pytest.raises(HTTPException) as exc:
        _resolve_cost_range("custom", "2026-01-01", future)
    assert exc.value.status_code == 422


def test_range_over_13_months_rejected():
    with pytest.raises(HTTPException) as exc:
        _resolve_cost_range("custom", "2023-01-01", "2024-06-01")
    assert exc.value.status_code == 422


def test_unknown_range_rejected():
    with pytest.raises(HTTPException) as exc:
        _resolve_cost_range("nonsense", None, None)
    assert exc.value.status_code == 422


def test_cost_query_body_default_is_billing_month_to_date():
    body = _cost_query_body()
    assert body["timeframe"] == "BillingMonthToDate"
    assert "timePeriod" not in body
    assert "grouping" not in body["dataset"]


def test_cost_query_body_custom_range_and_grouping():
    body = _cost_query_body(group_by_service=True, from_date=date(2026, 1, 1), to_date=date(2026, 1, 31))
    assert body["timeframe"] == "Custom"
    assert body["timePeriod"]["from"].startswith("2026-01-01")
    assert body["timePeriod"]["to"].startswith("2026-01-31")
    assert body["dataset"]["grouping"][0]["name"] == "ServiceName"


def test_extract_cost_rows_maps_columns_to_values():
    payload = {
        "properties": {
            "columns": [{"name": "Cost"}, {"name": "ServiceName"}],
            "rows": [[12.5, "Storage"], [3.0, "Compute"]],
        }
    }
    rows = _extract_cost_rows(payload)
    assert rows == [
        {"Cost": 12.5, "ServiceName": "Storage"},
        {"Cost": 3.0, "ServiceName": "Compute"},
    ]


def test_cache_age_minutes():
    assert _cache_age_minutes(None) is None
    recent = datetime.utcnow().isoformat()
    age = _cache_age_minutes(recent)
    assert age is not None and age < 1
