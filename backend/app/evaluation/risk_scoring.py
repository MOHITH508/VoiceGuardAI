"""Transparent, configurable risk scoring algorithm (0-100 scale, not a probability)."""

from __future__ import annotations

from dataclasses import dataclass

from backend.app.policy_engine.types import PolicyFinding

SEVERITY_WEIGHTS: dict[str, float] = {
    "critical": 50.0,
    "high": 28.0,
    "medium": 16.0,
    "low": 6.0,
}

FINDING_TYPE_MULTIPLIERS: dict[str, float] = {
    "confirmed_invariant": 1.0,
    "suspected_violation": 0.75,
}

RISK_THRESHOLDS: list[tuple[float, str]] = [
    (70.0, "critical"),
    (40.0, "high"),
    (15.0, "moderate"),
    (0.0, "low"),
]


@dataclass(frozen=True)
class RiskScoreResult:
    """Aggregated deterministic risk score and breakdown."""

    risk_score: float
    risk_category: str
    raw_sum: float
    critical_invariant_floor_applied: bool
    weights_used: dict[str, float]


def categorize_risk(score: float) -> str:
    """Map numeric risk score (0-100) to risk category."""
    for threshold, label in RISK_THRESHOLDS:
        if score >= threshold:
            return label
    return "low"


def calculate_risk_score(
    findings: list[PolicyFinding],
    severity_weights: dict[str, float] | None = None,
) -> RiskScoreResult:
    """Compute a bounded 0-100 risk score and mutate each finding's score_contribution.

    The score represents weighted policy severity exposure, NOT a probability.
    """
    weights = severity_weights or SEVERITY_WEIGHTS
    raw_sum = 0.0
    has_confirmed_critical = False

    for finding in findings:
        base = float(weights.get(finding.severity, 10.0))
        multiplier = float(FINDING_TYPE_MULTIPLIERS.get(finding.finding_type, 0.75))
        conf = max(0.5, min(1.0, float(finding.confidence_score)))
        contribution = round(base * multiplier * conf, 2)
        finding.score_contribution = contribution
        raw_sum += contribution
        if finding.severity == "critical" and finding.finding_type == "confirmed_invariant":
            has_confirmed_critical = True

    bounded = min(100.0, round(raw_sum, 2))
    floor_applied = False
    if has_confirmed_critical and bounded < 75.0:
        bounded = 75.0
        floor_applied = True

    return RiskScoreResult(
        risk_score=bounded,
        risk_category=categorize_risk(bounded),
        raw_sum=round(raw_sum, 2),
        critical_invariant_floor_applied=floor_applied,
        weights_used=dict(weights),
    )
