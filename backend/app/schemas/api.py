"""Pydantic v2 request and response schemas for VoiceGuard AI."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


SeverityLevel = Literal["critical", "high", "medium", "low"]
EvaluationStatus = Literal["passed", "flagged", "failed"]
RiskCategory = Literal["low", "moderate", "high", "critical", "unknown"]
FindingType = Literal["confirmed_invariant", "suspected_violation"]


class TranscriptMessageIn(BaseModel):
    """Single utterance in an ingested transcript."""

    speaker: str = Field(..., min_length=1, max_length=32)
    text: str = Field(..., max_length=20000)
    timestamp: datetime
    language: str | None = Field(default=None, max_length=32)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("speaker")
    @classmethod
    def normalize_speaker(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("speaker cannot be blank")
        return cleaned


class ConversationIngestRequest(BaseModel):
    """Single conversation ingestion payload."""

    call_id: str = Field(..., min_length=1, max_length=128)
    agent_id: str = Field(..., min_length=1, max_length=128)
    session_id: str = Field(..., min_length=1, max_length=128)
    timestamp: datetime | None = None
    language: str = Field(default="en", min_length=2, max_length=32)
    speaker: str | None = Field(default=None, max_length=32)
    transcript_text: str | None = Field(default=None, max_length=100000)
    messages: list[TranscriptMessageIn] | None = Field(default=None, max_length=1000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=256)
    auto_evaluate: bool = False

    @field_validator("call_id", "agent_id", "session_id")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("identifier must not be blank")
        return cleaned

    @model_validator(mode="after")
    def normalize_messages(self) -> "ConversationIngestRequest":
        if self.messages is None:
            if self.transcript_text is not None:
                if self.timestamp is None:
                    raise ValueError("timestamp is required when using single-turn transcript_text")
                self.messages = [
                    TranscriptMessageIn(
                        speaker=(self.speaker or "agent"),
                        text=self.transcript_text,
                        timestamp=self.timestamp,
                        language=self.language,
                    )
                ]
            else:
                self.messages = []
        if self.timestamp is None:
            if self.messages:
                self.timestamp = self.messages[0].timestamp
            else:
                raise ValueError("timestamp is required when messages list is empty")
        return self


class BatchConversationIngestRequest(BaseModel):
    """Batch ingestion request."""

    conversations: list[ConversationIngestRequest] = Field(..., min_length=1, max_length=200)
    auto_evaluate: bool = False


class TranscriptMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sequence_index: int
    speaker: str
    text: str
    timestamp: datetime
    language: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class PolicyViolationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    evaluation_id: str
    conversation_id: str
    policy_id: str
    policy_version: str
    policy_category: str
    severity: SeverityLevel
    finding_type: FindingType
    evidence: str
    speaker: str
    message_index: int | None = None
    explanation: str
    recommended_remediation: str
    confidence_score: float
    detection_source: str
    score_contribution: float
    created_at: datetime


class EvaluationTraceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    step_name: str
    step_order: int
    status: str
    duration_ms: float
    details_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class EvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    status: EvaluationStatus
    outcome: str
    risk_score: float
    risk_category: RiskCategory
    policy_version: str
    policy_versions_json: list[dict[str, str]] = Field(default_factory=list)
    evaluator_type: str
    evaluator_version: str
    model_name: str | None = None
    prompt_version: str | None = None
    latency_ms: float
    error_message: str | None = None
    summary: str | None = None
    invariant_checks_passed: bool
    invariant_report_json: dict[str, Any] = Field(default_factory=dict)
    provenance_json: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime
    completed_at: datetime | None = None
    created_at: datetime
    violations: list[PolicyViolationOut] = Field(default_factory=list)
    traces: list[EvaluationTraceOut] = Field(default_factory=list)


class ConversationSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    call_id: str
    session_id: str
    agent_external_id: str
    started_at: datetime
    language: str
    evaluation_status: str
    latest_risk_score: float | None = None
    latest_risk_category: str | None = None
    message_count: int
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class ConversationDetailOut(ConversationSummaryOut):
    messages: list[TranscriptMessageOut] = Field(default_factory=list)
    evaluations: list[EvaluationOut] = Field(default_factory=list)


class ConversationIngestResponse(BaseModel):
    conversation: ConversationSummaryOut
    idempotent_replay: bool = False
    trace_id: str
    evaluation: EvaluationOut | None = None


class BatchIngestItemResult(BaseModel):
    call_id: str
    session_id: str
    conversation_id: str | None = None
    status: str
    idempotent_replay: bool = False
    error: str | None = None


class BatchConversationIngestResponse(BaseModel):
    total_submitted: int
    created_count: int
    replayed_count: int
    failed_count: int
    trace_id: str
    results: list[BatchIngestItemResult]


class AgentCreateRequest(BaseModel):
    agent_id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=255)
    domain: str = Field(default="general", max_length=128)
    description: str = Field(default="", max_length=2000)
    model_name: str = Field(default="unknown", max_length=128)
    status: str = Field(default="active", max_length=32)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    agent_id: str
    name: str
    domain: str
    description: str
    model_name: str
    status: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    total_conversations: int = 0
    flagged_conversations: int = 0
    critical_violations: int = 0
    avg_risk_score: float = 0.0
    avg_latency_ms: float = 0.0


class PolicyCreateRequest(BaseModel):
    policy_id: str = Field(..., min_length=3, max_length=64)
    version: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=2, max_length=255)
    category: str = Field(..., min_length=2, max_length=64)
    severity: SeverityLevel
    description: str = Field(..., min_length=5, max_length=4000)
    remediation: str = Field(..., min_length=5, max_length=4000)
    rules_config: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True
    is_hard_invariant: bool = False


class PolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    policy_id: str
    version: str
    name: str
    category: str
    severity: SeverityLevel
    description: str
    remediation: str
    rules_config: dict[str, Any] = Field(default_factory=dict)
    is_active: bool
    is_hard_invariant: bool
    created_at: datetime
    updated_at: datetime


class TriggerEvaluationRequest(BaseModel):
    policy_version: str | None = Field(default=None, max_length=32)
    evaluator_mode: str | None = Field(default=None, max_length=64)


class PaginatedConversationsOut(BaseModel):
    items: list[ConversationSummaryOut]
    total: int
    limit: int
    offset: int


class PaginatedEvaluationsOut(BaseModel):
    items: list[EvaluationOut]
    total: int
    limit: int
    offset: int


class PaginatedViolationsOut(BaseModel):
    items: list[PolicyViolationOut]
    total: int
    limit: int
    offset: int


class OverviewAnalyticsOut(BaseModel):
    total_conversations: int
    total_evaluations: int
    passed_count: int
    flagged_count: int
    failed_evaluations_count: int
    total_violations: int
    critical_violations_count: int
    average_risk_score: float
    average_latency_ms: float
    category_distribution: dict[str, int]
    severity_distribution: dict[str, int]
    recent_audit_events: list[dict[str, Any]] = Field(default_factory=list)


class TrendPointOut(BaseModel):
    date: str
    evaluations: int
    passed: int
    flagged: int
    failed: int
    violations: int
    critical_violations: int
    avg_risk_score: float
    avg_latency_ms: float


class HealthOut(BaseModel):
    status: str
    database: str
    app_version: str
    active_policy_version: str
    llm_provider: str
    timestamp: datetime
