"""Tests for cost trend insight calculations."""
from __future__ import annotations

from app.services import azure_cost_service
from app.services.azure_cost_service import _billing_period_start, get_trend_insights


def test_trend_insights_with_previous_period(monkeypatch):
    current_period = _billing_period_start().isoformat()
    trend = [
        {"billing_period": "2026-05-01", "cost_usd": 1000.0},
        {"billing_period": current_period, "cost_usd": 500.0},
    ]
    monkeypatch.setattr(azure_cost_service, "get_cost_trend", lambda *args, **kwargs: trend)

    insights = get_trend_insights("sub-1", 500.0, db=None)
    assert insights["previous_cost"] == 1000.0
    assert insights["change_amount"] == -500.0
    assert insights["change_percent"] == -50.0
    assert insights["confidence"] == "medium"


def test_trend_insights_low_confidence_without_previous(monkeypatch):
    current_period = _billing_period_start().isoformat()
    trend = [{"billing_period": current_period, "cost_usd": 100.0}]
    monkeypatch.setattr(azure_cost_service, "get_cost_trend", lambda *args, **kwargs: trend)

    insights = get_trend_insights("sub-1", 100.0, db=None)
    assert insights["previous_cost"] is None
    assert insights["confidence"] == "low"
    assert "Previous billing period is not available for comparison." in insights["warnings"]
