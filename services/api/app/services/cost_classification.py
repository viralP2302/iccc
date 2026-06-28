"""Subscription classification and waste-signal rules.

The product-group / environment keyword rules and waste thresholds used to be
hardcoded inline in ``azure_cost_service``. They live here as data so they can
be reasoned about, unit-tested, and optionally overridden at runtime via a JSON
file pointed to by ``CLASSIFICATION_RULES_PATH`` - without code changes.

Personal/owner name heuristics are intentionally NOT shipped in code. They are
opt-in through the ``WASTE_OWNER_KEYWORDS`` setting (comma-separated).
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

from app.config import settings


logger = logging.getLogger(__name__)

DEFAULT_PRODUCT_GROUP = "Other"
DEFAULT_ENVIRONMENT = "Other"

# Ordered list of (match terms, product group). First matching rule wins.
DEFAULT_PRODUCT_GROUP_RULES: list[tuple[list[str], str]] = [
    (["cortex"], "Cortex"),
    (["koreai", "korea"], "KoreAI"),
    (["noor"], "Noor"),
    (["aegis"], "Aegis"),
    (["pmo"], "PMO"),
    (["inceptionclaw", "openclaw"], "InceptionClaw"),
    (["novaapp", "nova"], "NovaApp"),
    (["mubadala", "mbo"], "Mubadala"),
    (["inalpha"], "InAlpha"),
    (["energyai", "energy"], "EnergyAI"),
    (["aijudge"], "AIJudge"),
    (["aicos"], "AICos"),
    (["chairman", "doh", "dge"], "Government"),
    (["github"], "GitHub"),
    (["sandbox", "sbx", "poc", "hackathon", "demo", "lab", "script", "yeji"], "Sandbox"),
    (["platform", "connectivity", "identity", "shared", "security", "management", "backup"], "Platform"),
    (["marketing", "growth"], "Internal"),
    (["gpu"], "GPU Infrastructure"),
    (["data", "dataeng", "saas"], "Data Platform"),
]

# Ordered list of (match terms, environment). First matching rule wins.
# Note: "pre-prod" variants must precede "prod" because "preprod" contains "prod".
DEFAULT_ENVIRONMENT_RULES: list[tuple[list[str], str]] = [
    (["preprod", "pre-prod", "prprd"], "Pre-Production"),
    (["prod"], "Production"),
    (["dev"], "Development"),
    (["qa", "test"], "QA/Test"),
    (["staging", "stg", "uat"], "Staging"),
    (["sandbox", "sbx", "poc", "hackathon", "demo", "lab"], "Sandbox"),
]

DEFAULT_WASTE_THRESHOLDS: dict[str, float] = {
    "nonprod_env_cost": 5000.0,
    "test_keyword_cost": 1000.0,
    # Materiality floor: a subscription must spend more than this for ANY
    # cost-based waste signal to fire. Stops near-zero subscriptions (e.g. a QA
    # sub with a few dollars of free networking) from cluttering the waste list
    # and skewing the org rollups.
    "min_waste_cost": 10.0,
}

DEFAULT_WASTE_ENVIRONMENTS: list[str] = ["Sandbox", "QA/Test"]
DEFAULT_TEST_KEYWORDS: list[str] = ["test", "poc", "hackathon", "demo"]


def _default_config() -> dict[str, Any]:
    return {
        "product_group_rules": [(list(terms), group) for terms, group in DEFAULT_PRODUCT_GROUP_RULES],
        "environment_rules": [(list(terms), env) for terms, env in DEFAULT_ENVIRONMENT_RULES],
        "thresholds": dict(DEFAULT_WASTE_THRESHOLDS),
        "waste_environments": list(DEFAULT_WASTE_ENVIRONMENTS),
        "test_keywords": list(DEFAULT_TEST_KEYWORDS),
    }


def _merge_override(config: dict[str, Any], override: Any) -> None:
    if not isinstance(override, dict):
        return

    product_rules = override.get("product_group_rules")
    if isinstance(product_rules, list):
        rules: list[tuple[list[str], str]] = []
        for item in product_rules:
            if not isinstance(item, dict):
                continue
            terms = item.get("terms")
            group = item.get("group")
            if isinstance(terms, list) and group:
                rules.append(([str(term).lower() for term in terms], str(group)))
        if rules:
            config["product_group_rules"] = rules

    environment_rules = override.get("environment_rules")
    if isinstance(environment_rules, list):
        rules = []
        for item in environment_rules:
            if not isinstance(item, dict):
                continue
            terms = item.get("terms")
            environment = item.get("environment")
            if isinstance(terms, list) and environment:
                rules.append(([str(term).lower() for term in terms], str(environment)))
        if rules:
            config["environment_rules"] = rules

    thresholds = override.get("thresholds")
    if isinstance(thresholds, dict):
        for key in ("nonprod_env_cost", "test_keyword_cost", "min_waste_cost"):
            if key in thresholds:
                try:
                    config["thresholds"][key] = float(thresholds[key])
                except (TypeError, ValueError):
                    logger.warning("Ignoring non-numeric classification threshold %s", key)

    waste_environments = override.get("waste_environments")
    if isinstance(waste_environments, list):
        config["waste_environments"] = [str(env) for env in waste_environments]

    test_keywords = override.get("test_keywords")
    if isinstance(test_keywords, list):
        config["test_keywords"] = [str(keyword).lower() for keyword in test_keywords]


@lru_cache(maxsize=1)
def _load_config() -> dict[str, Any]:
    config = _default_config()
    path = settings.classification_rules_path
    if path:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                _merge_override(config, json.load(handle))
        except FileNotFoundError:
            logger.warning("CLASSIFICATION_RULES_PATH set but file was not found: %s", path)
        except (json.JSONDecodeError, ValueError) as exc:
            logger.warning("Failed to parse classification rules at %s: %s", path, exc)
    return config


def reload_config() -> None:
    """Clear the cached rule config (used in tests / after config changes)."""
    _load_config.cache_clear()


def _waste_owner_keywords() -> list[str]:
    raw = settings.waste_owner_keywords or ""
    return [keyword.strip().lower() for keyword in raw.split(",") if keyword.strip()]


def classify(name: str) -> tuple[str, str]:
    """Return (product_group, environment) for a subscription name."""
    value = (name or "").lower()
    config = _load_config()

    product_group = DEFAULT_PRODUCT_GROUP
    for terms, group in config["product_group_rules"]:
        if any(term in value for term in terms):
            product_group = group
            break

    environment = DEFAULT_ENVIRONMENT
    for terms, env in config["environment_rules"]:
        if any(term in value for term in terms):
            environment = env
            break

    return product_group, environment


def is_waste_signal(name: str, state: str, cost: float, environment: str = "") -> bool:
    value = (name or "").lower()
    config = _load_config()
    thresholds = config["thresholds"]
    min_cost = thresholds.get("min_waste_cost", 0.0)

    # Materiality floor: never flag a near-zero subscription as waste. This keeps
    # trivially-cheap (often free-tier) subscriptions out of the org waste list
    # and savings rollups, regardless of which rule below would otherwise match.
    if cost <= min_cost:
        return False

    if state == "Disabled" and cost > 0:
        return True
    if environment in config["waste_environments"] and cost > thresholds["nonprod_env_cost"]:
        return True
    if any(term in value for term in config["test_keywords"]) and cost > thresholds["test_keyword_cost"]:
        return True

    owner_keywords = _waste_owner_keywords()
    if owner_keywords:
        spaced = f" {value.replace('-', ' ')} "
        if any(f" {keyword} " in spaced for keyword in owner_keywords):
            return True
    return False


def waste_reason(name: str, state: str, cost: float, environment: str) -> str:
    config = _load_config()
    thresholds = config["thresholds"]

    if state == "Disabled" and cost > 0:
        return f"Disabled subscription with ${cost:,.0f} spend this month"
    if environment in config["waste_environments"] and cost > thresholds["nonprod_env_cost"]:
        return f"{environment} environment with ${cost:,.0f} spend - review if still needed"
    if any(term in (name or "").lower() for term in config["test_keywords"]) and cost > thresholds["test_keyword_cost"]:
        return "Test/POC subscription with high spend - confirm owner"
    return "Potential personal or unclear subscription ownership - confirm owner"
