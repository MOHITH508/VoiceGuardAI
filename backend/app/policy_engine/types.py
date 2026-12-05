"""Core data structures for the VoiceGuard AI Policy Engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

Severity = Literal["critical", "high", "medium", "low"]
FindingType = Literal["confirmed_invariant", "suspected_violation"]


@dataclass(frozen=True)
class TranscriptTurn:
    """Normalized conversation turn evaluated by policy rules."""

    sequence_index: int
    speaker: str
    text: str
    timestamp: datetime
    language: str = "en"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PolicyDefinition:
    """Versioned policy configuration loaded from database or defaults."""

    policy_id: str
    version: str
    name: str
    category: str
    severity: Severity
    description: str
    remediation: str
    rules_config: dict[str, Any]
    is_active: bool = True
    is_hard_invariant: bool = False
    policy_pk: str | None = None


@dataclass
class PolicyFinding:
    """Structured violation finding produced by deterministic or LLM evaluators."""

    policy_id: str
    policy_version: str
    policy_category: str
    severity: Severity
    finding_type: FindingType
    evidence: str
    speaker: str
    message_index: int | None
    explanation: str
    recommended_remediation: str
    confidence_score: float
    detection_source: str = "deterministic_rule"
    policy_pk: str | None = None
    score_contribution: float = 0.0
