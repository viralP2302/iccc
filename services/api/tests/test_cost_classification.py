"""Tests for subscription classification and waste-signal rules."""
from __future__ import annotations

import json

import pytest

from app.services import cost_classification
from app.services.azure_cost_service import auto_classify, is_waste_signal, waste_reason


@pytest.fixture(autouse=True)
def _fresh_rules():
    # Each test starts with a cleared rule cache so prior overrides don't leak.
    cost_classification.reload_config()
    yield
    cost_classification.reload_config()


@pytest.mark.parametrize(
    "name,expected_group",
    [
        ("cortex-prod-01", "Cortex"),
        ("koreai-dev", "KoreAI"),
        ("inceptionclaw-gateway", "InceptionClaw"),
        ("gpu-cluster", "GPU Infrastructure"),
        ("totally-unknown-sub", "Other"),
    ],
)
def test_classify_product_group(name, expected_group):
    group, _ = auto_classify(name)
    assert group == expected_group


@pytest.mark.parametrize(
    "name,expected_env",
    [
        ("app-prod", "Production"),
        ("app-dev", "Development"),
        ("app-qa", "QA/Test"),
        ("app-staging", "Staging"),
        ("plain-name", "Other"),
    ],
)
def test_classify_environment(name, expected_env):
    _, environment = auto_classify(name)
    assert environment == expected_env


def test_preprod_takes_precedence_over_prod():
    # "preprod" contains the substring "prod"; rule order must classify it correctly.
    _, environment = auto_classify("payments-preprod")
    assert environment == "Pre-Production"


def test_classify_handles_blank_name():
    assert auto_classify("") == ("Other", "Other")


def test_waste_disabled_subscription_with_spend():
    assert is_waste_signal("anything", "Disabled", 12.0, "Production") is True


def test_waste_materiality_floor_ignores_near_zero_subscriptions(monkeypatch):
    # A near-zero subscription (e.g. a QA sub with a few dollars of free
    # networking) must never be flagged as waste, regardless of which rule
    # would otherwise match - it only skews the org rollups.
    assert is_waste_signal("anything", "Disabled", 1.0, "Production") is False
    monkeypatch.setattr(cost_classification.settings, "waste_owner_keywords", "viral")
    assert is_waste_signal("viral-platform", "Enabled", 5.0, "Production") is False
    # Just above the floor with a matching rule still flags.
    assert is_waste_signal("anything", "Disabled", 11.0, "Production") is True


def test_waste_nonprod_environment_over_threshold():
    assert is_waste_signal("sbx-app", "Enabled", 6000.0, "Sandbox") is True
    assert is_waste_signal("sbx-app", "Enabled", 4000.0, "Sandbox") is False


def test_waste_test_keyword_over_threshold():
    assert is_waste_signal("demo-thing", "Enabled", 2000.0, "Other") is True
    assert is_waste_signal("demo-thing", "Enabled", 500.0, "Other") is False


def test_personal_name_heuristic_is_off_by_default():
    # Personal names are no longer hardcoded; with no keywords configured a
    # name like "viral" must NOT flag a healthy subscription.
    assert is_waste_signal("viral-platform", "Enabled", 100.0, "Production") is False


def test_waste_owner_keywords_are_opt_in(monkeypatch):
    monkeypatch.setattr(cost_classification.settings, "waste_owner_keywords", "viral, roop")
    assert is_waste_signal("viral-platform", "Enabled", 100.0, "Production") is True
    assert is_waste_signal("shared-platform", "Enabled", 100.0, "Production") is False


def test_waste_reason_messages():
    assert "Disabled subscription" in waste_reason("x", "Disabled", 10.0, "Production")
    assert "environment" in waste_reason("x", "Enabled", 6000.0, "Sandbox")
    assert "Test/POC" in waste_reason("demo", "Enabled", 2000.0, "Other")


def test_classification_rules_path_override(monkeypatch, tmp_path):
    override = {
        "product_group_rules": [{"terms": ["zeta"], "group": "ZetaCorp"}],
        "thresholds": {"test_keyword_cost": 50.0},
    }
    rules_file = tmp_path / "rules.json"
    rules_file.write_text(json.dumps(override), encoding="utf-8")

    monkeypatch.setattr(cost_classification.settings, "classification_rules_path", str(rules_file))
    cost_classification.reload_config()

    group, _ = auto_classify("zeta-prod")
    assert group == "ZetaCorp"
    # Built-in product rules are replaced by the override list.
    assert auto_classify("cortex-prod")[0] == "Other"
    # Threshold override applies.
    assert is_waste_signal("demo-thing", "Enabled", 75.0, "Other") is True
