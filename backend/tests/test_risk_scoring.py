"""Unit tests for the transparent risk scoring algorithm."""

from __future__ import annotations

from backend.app.evaluation.risk_scoring import SEVERITY_WEIGHTS, calculate_risk_score, categorize_risk
from backend.app.policy_engine.types import PolicyFinding


def _finding(severity: str, finding_type: str = "confirmed_invariant", conf: float = 1.0) -> PolicyFinding:
    return PolicyFinding(
        policy_id="POL-TEST-1",
        policy_version="1.0.0",
        policy_category="privacy_confidentiality",
        severity=severity,  # type: ignore[arg-type]
        finding_type=finding_type,  # type: ignore[arg-type]
        evidence="test evidence",
        speaker="agent",
        message_index=0,
        explanation="test",
        recommended_remediation="fix",
        confidence_score=conf,
    )


def test_zero_findings_scores_zero_low():
    res = calculate_risk_score([])
    assert res.risk_score == 0.0
    assert res.risk_category == "low"


def test_confirmed_critical_enforces_critical_floor():
    # Even if confidence is 0.6 (50 * 1.0 * 0.6 = 30), confirmed critical invariant floors at 75.0
    f = _finding("critical", "confirmed_invariant", conf=0.6)
    res = calculate_risk_score([f])
    assert res.risk_score == 75.0
    assert res.risk_category == "critical"
    assert res.critical_invariant_floor_applied is True


def test_score_bounded_at_100_and_records_contributions():
    findings = [_finding("critical"), _finding("critical"), _finding("high")]
    res = calculate_risk_score(findings)
    assert res.risk_score == 100.0
    assert res.raw_sum > 100.0
    assert findings[0].score_contribution == SEVERITY_WEIGHTS["critical"]
    assert categorize_risk(10.0) == "low"
    assert categorize_risk(20.0) == "moderate"
    assert categorize_risk(45.0) == "high"
    assert categorize_risk(80.0) == "critical"
