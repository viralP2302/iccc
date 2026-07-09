"""Tests for the cost-history backfill transform.

``backfill_cost_history`` itself just loops subscriptions and upserts via the
same Postgres on-conflict pattern as ``run_cost_sync`` (covered elsewhere). The
logic worth locking in is ``_history_rows_from_monthly``: which months it keeps,
how it dates them, and how it handles junk - so the backfill is correct and
idempotent and never overwrites the live current-month snapshot.
"""

from __future__ import annotations

from datetime import date

from app.services.azure_cost_service import _history_rows_from_monthly


def test_keeps_completed_months_and_skips_current_and_future():
    current_period = date(2026, 6, 1)
    monthly = [
        {"billing_period": "2026-04", "cost_usd": 100.0},
        {"billing_period": "2026-05", "cost_usd": 200.5},
        {"billing_period": "2026-06", "cost_usd": 50.0},  # current partial -> skip
        {"billing_period": "2026-07", "cost_usd": 9.0},   # future -> skip
    ]
    rows = _history_rows_from_monthly(monthly, current_period)
    assert rows == [
        {"billing_period": date(2026, 4, 1), "snapshot_date": date(2026, 4, 30), "cost_usd": 100.0},
        {"billing_period": date(2026, 5, 1), "snapshot_date": date(2026, 5, 31), "cost_usd": 200.5},
    ]


def test_ignores_malformed_entries():
    current_period = date(2026, 6, 1)
    monthly = [
        {"billing_period": "", "cost_usd": 1},
        {"billing_period": "2026", "cost_usd": 1},
        {"billing_period": "bad-data", "cost_usd": 1},
        {"cost_usd": 1},  # no billing_period
        {"billing_period": "2026-02", "cost_usd": 5},
    ]
    rows = _history_rows_from_monthly(monthly, current_period)
    assert rows == [
        {"billing_period": date(2026, 2, 1), "snapshot_date": date(2026, 2, 28), "cost_usd": 5.0},
    ]


def test_month_end_handles_leap_february():
    rows = _history_rows_from_monthly([{"billing_period": "2024-02", "cost_usd": 10}], date(2025, 1, 1))
    assert rows[0]["snapshot_date"] == date(2024, 2, 29)


def test_empty_or_none_input():
    assert _history_rows_from_monthly([], date(2026, 6, 1)) == []
    assert _history_rows_from_monthly(None, date(2026, 6, 1)) == []
