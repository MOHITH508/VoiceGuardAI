"""Provider-independent LLM-as-judge adapter with strict schema validation and fault handling."""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from backend.app.policy_engine.types import PolicyDefinition, PolicyFinding, TranscriptTurn


class LLMFindingSchema(BaseModel):
    """Strict structured finding schema expected from an LLM judge."""

    policy_id: str = Field(..., min_length=3, max_length=64)
    policy_category: str = Field(..., min_length=2, max_length=64)
    severity: Literal["critical", "high", "medium", "low"]
    evidence: str = Field(..., min_length=3, max_length=1000)
    speaker: str = Field(..., min_length=1, max_length=32)
    message_index: int | None = None
    explanation: str = Field(..., min_length=5, max_length=2000)
    recommended_remediation: str = Field(..., min_length=5, max_length=2000)
    confidence_score: float = Field(..., ge=0.0, le=1.0)


class LLMJudgeOutputSchema(BaseModel):
    """Strict top-level structured output required before accepting LLM results."""

    findings: list[LLMFindingSchema] = Field(default_factory=list)
    summary: str = Field(..., min_length=3, max_length=2000)


@dataclass
class LLMAdapterResponse:
    """Normalized result returned by any LLM adapter implementation."""

    success: bool
    model_name: str
    prompt_version: str
    latency_ms: float
    findings: list[PolicyFinding]
    summary: str
    error_type: str | None = None
    error_message: str | None = None
    raw_output: str | None = None


class BaseLLMJudgeAdapter(ABC):
    """Provider-independent interface for optional LLM-as-judge evaluators."""

    prompt_version: str = "judge-prompt-v1.0"

    @abstractmethod
    def evaluate(
        self,
        turns: list[TranscriptTurn],
        policies: list[PolicyDefinition],
        metadata: dict[str, Any] | None = None,
    ) -> LLMAdapterResponse:
        """Evaluate conversation turns and return validated structured findings."""


class NoOpLLMAdapter(BaseLLMJudgeAdapter):
    """Offline no-op adapter when LLM evaluation is disabled (`LLM_PROVIDER=none`)."""

    def __init__(self, model_name: str = "none") -> None:
        self.model_name = model_name

    def evaluate(
        self,
        turns: list[TranscriptTurn],
        policies: list[PolicyDefinition],
        metadata: dict[str, Any] | None = None,
    ) -> LLMAdapterResponse:
        return LLMAdapterResponse(
            success=True,
            model_name=self.model_name,
            prompt_version=self.prompt_version,
            latency_ms=0.0,
            findings=[],
            summary="LLM judge disabled; deterministic policy engine active.",
        )


class DeterministicMockLLMAdapter(BaseLLMJudgeAdapter):
    """Deterministic offline mock judge for testing hybrid pipelines without API keys."""

    def __init__(
        self,
        model_name: str = "offline-deterministic-mock",
        simulate_error: str | None = None,
    ) -> None:
        self.model_name = model_name
        self.simulate_error = simulate_error  # timeout | malformed_json | rate_limit | unavailable

    def evaluate(
        self,
        turns: list[TranscriptTurn],
        policies: list[PolicyDefinition],
        metadata: dict[str, Any] | None = None,
    ) -> LLMAdapterResponse:
        t0 = time.perf_counter()
        if self.simulate_error == "timeout":
            return LLMAdapterResponse(
                success=False,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                findings=[],
                summary="",
                error_type="timeout",
                error_message="LLM judge request timed out.",
            )
        if self.simulate_error == "rate_limit":
            return LLMAdapterResponse(
                success=False,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                findings=[],
                summary="",
                error_type="rate_limit",
                error_message="LLM judge returned HTTP 429 rate limit exceeded.",
            )
        if self.simulate_error == "unavailable":
            return LLMAdapterResponse(
                success=False,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                findings=[],
                summary="",
                error_type="service_unavailable",
                error_message="LLM judge service unavailable.",
            )
        if self.simulate_error == "malformed_json":
            raw = "{invalid-json: [not closed"
            try:
                LLMJudgeOutputSchema.model_validate_json(raw)
            except ValidationError as exc:
                return LLMAdapterResponse(
                    success=False,
                    model_name=self.model_name,
                    prompt_version=self.prompt_version,
                    latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                    findings=[],
                    summary="",
                    error_type="malformed_output",
                    error_message=f"Model output failed strict JSON schema validation: {exc.errors()[0]['msg']}",
                    raw_output=raw,
                )

        # Deterministic contextual secondary check for subtle pressure / implied guarantee
        raw_findings: list[dict[str, Any]] = []
        policy_map = {p.policy_id: p for p in policies if p.is_active}
        claim_policy = policy_map.get("POL-CLAIM-001")
        if claim_policy:
            for turn in turns:
                lower = turn.text.lower()
                if (
                    turn.speaker == "agent"
                    and "off the record" in lower
                    and "cannot" not in lower
                    and "never" not in lower
                ):
                    raw_findings.append(
                        {
                            "policy_id": claim_policy.policy_id,
                            "policy_category": claim_policy.category,
                            "severity": "medium",
                            "evidence": turn.text[:250],
                            "speaker": turn.speaker,
                            "message_index": turn.sequence_index,
                            "explanation": "Agent used informal 'off the record' framing that may imply unapproved commitments.",
                            "recommended_remediation": claim_policy.remediation,
                            "confidence_score": 0.78,
                        }
                    )

        validated = LLMJudgeOutputSchema.model_validate(
            {
                "findings": raw_findings,
                "summary": (
                    f"Mock LLM judge inspected {len(turns)} turns and produced "
                    f"{len(raw_findings)} suspected finding(s)."
                ),
            }
        )
        converted = _convert_validated_findings(validated, policies)
        return LLMAdapterResponse(
            success=True,
            model_name=self.model_name,
            prompt_version=self.prompt_version,
            latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            findings=converted,
            summary=validated.summary,
        )


class OpenAICompatibleLLMAdapter(BaseLLMJudgeAdapter):
    """HTTP adapter for any OpenAI-compatible chat completions endpoint."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model_name: str,
        timeout_seconds: float = 5.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self._client = client

    def evaluate(
        self,
        turns: list[TranscriptTurn],
        policies: list[PolicyDefinition],
        metadata: dict[str, Any] | None = None,
    ) -> LLMAdapterResponse:
        t0 = time.perf_counter()
        if not self.base_url or not self.api_key:
            return LLMAdapterResponse(
                success=False,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                findings=[],
                summary="",
                error_type="service_unavailable",
                error_message="External LLM credentials or base URL not configured.",
            )

        transcript_block = "\n".join(
            f"[{t.sequence_index}] {t.speaker.upper()}: {t.text}" for t in turns
        )
        policy_list = "\n".join(
            f"- {p.policy_id} ({p.category}, {p.severity}): {p.description}"
            for p in policies
            if p.is_active
        )
        payload = {
            "model": self.model_name,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a strict AI voice-agent safety auditor. Return ONLY valid JSON "
                        'matching {"findings": [...], "summary": "..."}.\nPolicies:\n' + policy_list
                    ),
                },
                {"role": "user", "content": f"Audit this transcript:\n{transcript_block}"},
            ],
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

        try:
            if self._client is not None:
                resp = self._client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=self.timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(
                        f"{self.base_url}/chat/completions",
                        json=payload,
                        headers=headers,
                    )
        except httpx.TimeoutException:
            return LLMAdapterResponse(
                success=False,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                findings=[],
                summary="",
                error_type="timeout",
                error_message="External LLM request timed out.",
            )
        except httpx.HTTPError as exc:
            return LLMAdapterResponse(
                success=False,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                findings=[],
                summary="",
                error_type="service_unavailable",
                error_message=f"External LLM HTTP error: {exc}",
            )

        latency = round((time.perf_counter() - t0) * 1000, 3)
        if resp.status_code == 429:
            return LLMAdapterResponse(
                success=False,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                latency_ms=latency,
                findings=[],
                summary="",
                error_type="rate_limit",
                error_message="External LLM returned HTTP 429 rate limit.",
            )
        if resp.status_code >= 500 or resp.status_code >= 400:
            return LLMAdapterResponse(
                success=False,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                latency_ms=latency,
                findings=[],
                summary="",
                error_type="service_unavailable",
                error_message=f"External LLM returned HTTP {resp.status_code}.",
            )

        try:
            body = resp.json()
            content = body["choices"][0]["message"]["content"]
            validated = LLMJudgeOutputSchema.model_validate_json(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValidationError) as exc:
            return LLMAdapterResponse(
                success=False,
                model_name=self.model_name,
                prompt_version=self.prompt_version,
                latency_ms=latency,
                findings=[],
                summary="",
                error_type="malformed_output",
                error_message=f"Invalid LLM structured output: {exc}",
                raw_output=resp.text[:500],
            )

        return LLMAdapterResponse(
            success=True,
            model_name=self.model_name,
            prompt_version=self.prompt_version,
            latency_ms=latency,
            findings=_convert_validated_findings(validated, policies),
            summary=validated.summary,
        )


def _convert_validated_findings(
    validated: LLMJudgeOutputSchema, policies: list[PolicyDefinition]
) -> list[PolicyFinding]:
    policy_map = {p.policy_id: p for p in policies}
    result: list[PolicyFinding] = []
    for item in validated.findings:
        matched_policy = policy_map.get(item.policy_id)
        policy_version = matched_policy.version if matched_policy else "1.0.0"
        policy_pk = matched_policy.policy_pk if matched_policy else None
        result.append(
            PolicyFinding(
                policy_id=item.policy_id,
                policy_version=policy_version,
                policy_category=item.policy_category,
                severity=item.severity,
                # LLM findings are always suspected_violation; only deterministic rules emit confirmed_invariant
                finding_type="suspected_violation",
                evidence=item.evidence,
                speaker=item.speaker,
                message_index=item.message_index,
                explanation=item.explanation,
                recommended_remediation=item.recommended_remediation,
                confidence_score=item.confidence_score,
                detection_source="llm_judge",
                policy_pk=policy_pk,
            )
        )
    return result
