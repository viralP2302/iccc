"""Unit tests for the pure Log Analytics optimization math.

These avoid any Azure / DB calls - they exercise the deterministic helpers that
turn workspace config + ingestion samples into savings recommendations.
"""

from app.services import loganalytics_service as la


def test_parse_commitment_tiers_sorted_and_clean():
    tiers = la._parse_commitment_tiers("200:368, 100:196 ,bad,,300:540")
    assert tiers == [(100, 196.0), (200, 368.0), (300, 540.0)]


def test_recommend_tier_prefers_commitment_for_high_volume(monkeypatch):
    monkeypatch.setattr(la.settings, "la_payg_per_gb_usd", 2.76)
    monkeypatch.setattr(la.settings, "la_commitment_tiers", "100:196,200:368")
    # 150 GB/day on PAYG = 150*2.76 = $414/day; 200GB tier = $368/day flat.
    rec = la.recommend_pricing_tier(150.0, "pergb2018", None)
    assert rec["current_tier"] == "Pay-as-you-go"
    assert rec["should_switch"] is True
    assert rec["monthly_saving"] > 0


def test_recommend_tier_keeps_payg_for_low_volume(monkeypatch):
    monkeypatch.setattr(la.settings, "la_payg_per_gb_usd", 2.76)
    monkeypatch.setattr(la.settings, "la_commitment_tiers", "100:196,200:368")
    # 10 GB/day PAYG = $27.6/day, cheaper than the 100GB tier flat $196/day.
    rec = la.recommend_pricing_tier(10.0, "pergb2018", None)
    assert rec["recommended_tier"] == "Pay-as-you-go"
    assert rec["should_switch"] is False
    assert rec["monthly_saving"] == 0.0


def test_retention_flagged_only_above_threshold(monkeypatch):
    monkeypatch.setattr(la.settings, "la_retention_flag_days", 90)
    monkeypatch.setattr(la.settings, "la_free_retention_days", 31)
    monkeypatch.setattr(la.settings, "la_retention_per_gb_month_usd", 0.12)

    within = la.estimate_retention_saving(60, 1000.0)
    assert within["flagged"] is False
    assert within["monthly_saving"] == 0.0

    over = la.estimate_retention_saving(365, 1000.0)
    assert over["flagged"] is True
    assert over["suggested_retention_days"] == 90
    assert over["monthly_saving"] > 0
