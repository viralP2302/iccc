from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import SecurityRule

# Outcome precedence when multiple rules fire: flag beats manual beats safe.
_OUTCOME_RANK = {"safe": 0, "manual": 1, "flag": 2}
_RANK_OUTCOME = {v: k for k, v in _OUTCOME_RANK.items()}


@dataclass(frozen=True)
class AppSignals:
    """Normalized inputs the security checklist evaluates for one app."""

    owner_resolved: bool
    account_enabled: bool | None
    sso_type: str
    is_microsoft: bool
    has_privileged_direct: bool
    direct_user_count: int
    has_access: bool


def load_rules(db: Session) -> list[SecurityRule]:
    """All security-checklist rules (enabled and disabled), stable ordering."""
    return db.query(SecurityRule).order_by(SecurityRule.created_at.asc()).all()


def _rule_fires(rule: SecurityRule, s: AppSignals) -> bool:
    """Whether a single checklist rule matches the app signals."""
    if rule.key == "disabled_with_access":
        return s.account_enabled is False and s.has_access
    if rule.key == "privileged_role":
        return s.has_privileged_direct
    if rule.key == "many_direct_users":
        threshold = rule.threshold if rule.threshold is not None else 50
        return s.direct_user_count > threshold
    if rule.key == "no_owner":
        return not s.owner_resolved and not s.is_microsoft
    if rule.key == "direct_users_on_sso":
        return s.sso_type != "none" and s.direct_user_count > 0 and not s.is_microsoft
    # Unknown/custom rule keys never fire until wired to a signal.
    return False


def classify_app(signals: AppSignals, rules: list[SecurityRule]) -> tuple[str, list[dict]]:
    """Return (classification, reasons).

    classification is "safe" | "flag" | "manual". reasons is a list of the rules
    that fired (key/label/severity/outcome) for display + audit. Precedence: any
    flag rule -> flag; else any manual rule -> manual; else safe."""
    reasons: list[dict] = []
    best_rank = _OUTCOME_RANK["safe"]

    for rule in rules:
        if not rule.enabled:
            continue
        if not _rule_fires(rule, signals):
            continue
        reasons.append(
            {
                "key": rule.key,
                "label": rule.label,
                "severity": rule.severity,
                "outcome": rule.outcome,
            }
        )
        best_rank = max(best_rank, _OUTCOME_RANK.get(rule.outcome, 0))

    return _RANK_OUTCOME[best_rank], reasons


def update_rule(
    db: Session,
    rule: SecurityRule,
    *,
    enabled: bool | None = None,
    severity: str | None = None,
    outcome: str | None = None,
    threshold: int | None = None,
    threshold_set: bool = False,
    updated_by_email: str | None = None,
) -> SecurityRule:
    """Apply an admin edit to a checklist rule."""
    if enabled is not None:
        rule.enabled = enabled
    if severity is not None:
        if severity not in {"high", "medium", "low"}:
            raise ValueError("severity must be high|medium|low")
        rule.severity = severity
    if outcome is not None:
        if outcome not in {"flag", "manual", "safe"}:
            raise ValueError("outcome must be flag|manual|safe")
        rule.outcome = outcome
    if threshold_set:
        rule.threshold = threshold
    rule.updated_by_email = updated_by_email
    rule.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(rule)
    return rule
