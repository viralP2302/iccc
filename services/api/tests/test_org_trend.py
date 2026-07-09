"""Tests for the org-wide spend trend.

Covers the two responsibilities of the feature:

1.  ``get_org_cost_trend`` aggregates the stored monthly history correctly -
    collapsing multiple snapshots per (subscription, period) to the period max,
    then summing across subscriptions, newest ``months`` only, ascending.
2.  ``get_org_trend_insights`` runs those points through the shared run-rate
    projection (same engine as the per-subscription insight).

The aggregation runs against an in-memory SQLite DB (FKs are not enforced there,
so we can insert history rows without seeding the registry).
"""

from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import SubscriptionCostHistory
from app.services import azure_cost_service
from app.services.azure_cost_service import (
    _billing_period_start,
    get_org_cost_trend,
    get_org_trend_insights,
)


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    # Create only the history table - the full metadata includes Postgres-only
    # column types (JSONB) that SQLite can't compile. The FK to the registry is
    # fine here because SQLite doesn't enforce it without PRAGMA foreign_keys.
    SubscriptionCostHistory.__table__.create(bind=engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _add(session, sub: str, period: str, cost: float, snapshot: str) -> None:
    session.add(
        SubscriptionCostHistory(
            subscription_id=sub,
            cost_usd=cost,
            currency="USD",
            billing_period=date.fromisoformat(period),
            snapshot_date=date.fromisoformat(snapshot),
            fetched_at=datetime.utcnow(),
        )
    )


def test_org_cost_trend_sums_period_max_across_subscriptions(db):
    # sub-a has two April snapshots; the period max (120) must win, not 100.
    _add(db, "sub-a", "2026-04-01", 100.0, "2026-04-15")
    _add(db, "sub-a", "2026-04-01", 120.0, "2026-04-30")
    _add(db, "sub-b", "2026-04-01", 50.0, "2026-04-30")
    _add(db, "sub-a", "2026-05-01", 200.0, "2026-05-31")
    _add(db, "sub-b", "2026-05-01", 80.0, "2026-05-31")
    db.commit()

    trend = get_org_cost_trend(6, db)
    assert trend == [
        {"billing_period": "2026-04-01", "cost_usd": 170.0},  # 120 + 50
        {"billing_period": "2026-05-01", "cost_usd": 280.0},  # 200 + 80
    ]


def test_org_cost_trend_respects_month_limit_and_orders_ascending(db):
    _add(db, "sub-a", "2026-01-01", 100.0, "2026-01-28")
    _add(db, "sub-a", "2026-02-01", 110.0, "2026-02-28")
    _add(db, "sub-a", "2026-03-01", 120.0, "2026-03-28")
    db.commit()

    trend = get_org_cost_trend(2, db)
    assert [row["billing_period"] for row in trend] == ["2026-02-01", "2026-03-01"]


def test_org_trend_insights_runs_projection(monkeypatch):
    current_period = _billing_period_start().isoformat()
    trend = [
        {"billing_period": "2026-05-01", "cost_usd": 1000.0},
        {"billing_period": current_period, "cost_usd": 400.0},
    ]
    monkeypatch.setattr(azure_cost_service, "get_org_cost_trend", lambda *a, **k: trend)

    insights = get_org_trend_insights(400.0, db=None)
    assert insights["previous_cost"] == 1000.0
    assert insights["change_amount"] == -600.0
    assert insights["change_percent"] == -60.0
    assert insights["confidence"] == "medium"
