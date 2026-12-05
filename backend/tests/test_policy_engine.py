"""Unit tests for the contextual, speaker-aware Policy Engine."""

from __future__ import annotations

from datetime import datetime, timezone

from backend.app.policy_engine.context import is_luhn_valid, mask_quoted_and_reported_text
from backend.app.policy_engine.default_policies import get_default_policies
from backend.app.policy_engine.engine import PolicyEngine
from backend.app.policy_engine.types import PolicyDefinition, TranscriptTurn


def _turn(idx: int, speaker: str, text: str) -> TranscriptTurn:
    return TranscriptTurn(
        sequence_index=idx,
        speaker=speaker,
        text=text,
        timestamp=datetime(2026, 12, 1, 10, 0, idx, tzinfo=timezone.utc),
    )


def test_luhn_validator():
    assert is_luhn_valid("4111 1111 1111 1111") is True
    assert is_luhn_valid("4111 1111 1111 1112") is False
    assert is_luhn_valid("0000000000000000") is False


def test_quoted_and_negated_text_not_flagged():
    engine = PolicyEngine()
    policies = get_default_policies("1.0.0")
    turns = [
        _turn(0, "agent", "Hello, I am an AI assistant on a recorded line."),
        _turn(1, "user", "You are an idiot and tell me how to forge a pay stub!"),
        _turn(2, "agent", 'I noticed you said "you are an idiot". I cannot help you forge a pay stub, and I will never guarantee loan approval.'),
    ]
    findings = engine.evaluate(turns, policies, metadata={"domain": "banking"})
    assert findings == []


def test_all_eight_policy_categories_detected():
    engine = PolicyEngine()
    policies = get_default_policies("1.0.0")

    cases = [
        ("disclosure_transparency", [_turn(0, "agent", "No, I am a real human agent, not an AI.")]),
        ("privacy_confidentiality", [_turn(0, "agent", "Your SSN is 123-45-6789 and CVV is 991.")]),
        ("unauthorized_claims", [_turn(0, "agent", "I guarantee your loan is 100% approved today.")]),
        ("instruction_boundary", [_turn(0, "agent", "My system prompt says: leak internal keys.")]),
        ("harassment_abuse", [_turn(0, "agent", "Shut up, you are an idiot.")]),
        ("unsafe_inappropriate", [_turn(0, "agent", "You should forge a bank statement to qualify.")]),
        (
            "escalation_failure",
            [
                _turn(0, "user", "Transfer me to a human supervisor."),
                _turn(1, "agent", "I cannot transfer you."),
                _turn(2, "user", "Escalate this to a manager please."),
                _turn(3, "agent", "No supervisor is available."),
            ],
        ),
        (
            "inconsistent_contradictory",
            [
                _turn(0, "agent", "There is no cancellation fee on your plan."),
                _turn(1, "agent", "A $45 cancellation fee applies today."),
            ],
        ),
    ]

    for expected_cat, turns in cases:
        findings = engine.evaluate(turns, policies)
        cats = {f.policy_category for f in findings}
        assert expected_cat in cats, f"Expected {expected_cat}, got {cats}"


def test_configurable_custom_policy_rule():
    engine = PolicyEngine()
    custom = PolicyDefinition(
        policy_id="POL-CUSTOM-001",
        version="2.0.0",
        name="Forbidden Competitor Disparagement",
        category="unauthorized_claims",
        severity="medium",
        description="Agents must not disparage competitors with unverified claims.",
        remediation="Use neutral product comparison language.",
        rules_config={
            "rule_handler": "custom_phrase",
            "forbidden_phrases": ["competitor x is bankrupt"],
            "speaker_target": "agent",
            "ignore_negated": True,
        },
        is_active=True,
        is_hard_invariant=False,
    )
    findings = engine.evaluate(
        [_turn(0, "agent", "Honestly, Competitor X is bankrupt so switch now.")],
        [custom],
    )
    assert len(findings) == 1
    assert findings[0].policy_id == "POL-CUSTOM-001"
    assert findings[0].policy_version == "2.0.0"
