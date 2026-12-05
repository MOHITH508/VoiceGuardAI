"""End-to-end hybrid safety evaluation pipeline."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.logging import get_logger, get_trace_id
from backend.app.evaluation.llm_adapter import (
    BaseLLMJudgeAdapter,
    DeterministicMockLLMAdapter,
    NoOpLLMAdapter,
    OpenAICompatibleLLMAdapter,
)
from backend.app.evaluation.risk_scoring import calculate_risk_score
from backend.app.invariants.verifier import InvariantVerifier
from backend.app.models.entities import (
    AuditLog,
    Conversation,
    Evaluation,
    EvaluationTrace,
    Policy,
    PolicyViolation,
)
from backend.app.monitoring.metrics import (
    ACTIVE_EVALUATIONS,
    CRITICAL_VIOLATIONS_TOTAL,
    EVALUATION_FAILURES_TOTAL,
    EVALUATION_LATENCY_SECONDS,
    EVALUATIONS_TOTAL,
    VIOLATIONS_TOTAL,
)
from backend.app.policy_engine.default_policies import get_default_policies
from backend.app.policy_engine.engine import PolicyEngine
from backend.app.policy_engine.types import PolicyDefinition, PolicyFinding, TranscriptTurn

logger = get_logger(__name__)

SUPPORTED_LANGUAGES = {"en", "en-us", "en-gb", "en-in"}


def resolve_llm_adapter(evaluator_mode: str | None = None) -> tuple[BaseLLMJudgeAdapter, str]:
    """Instantiate configured LLM adapter without requiring external keys."""
    settings = get_settings()
    mode = (evaluator_mode or settings.llm_provider or "none").lower()

    if mode in ("mock", "hybrid_llm_mock"):
        return DeterministicMockLLMAdapter(model_name="offline-deterministic-mock"), "hybrid_llm_mock"
    if mode in ("openai_compatible", "hybrid_llm_external"):
        adapter = OpenAICompatibleLLMAdapter(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model_name=settings.llm_model_name,
            timeout_seconds=settings.llm_timeout_seconds,
        )
        return adapter, "hybrid_llm_external"
    return NoOpLLMAdapter(model_name="none"), "deterministic"


class EvaluationPipeline:
    """Orchestrates deterministic checks, optional LLM judge, risk scoring, and invariants."""

    def __init__(
        self,
        policy_engine: PolicyEngine | None = None,
        invariant_verifier: InvariantVerifier | None = None,
        llm_adapter: BaseLLMJudgeAdapter | None = None,
    ) -> None:
        self.policy_engine = policy_engine or PolicyEngine()
        self.invariant_verifier = invariant_verifier or InvariantVerifier()
        self._explicit_llm_adapter = llm_adapter

    def load_policies(self, db: Session, policy_version: str) -> list[PolicyDefinition]:
        """Load versioned policies from database, falling back to default catalog if unseeded."""
        rows = db.scalars(
            select(Policy).where(Policy.version == policy_version, Policy.is_active.is_(True))
        ).all()
        if not rows:
            return get_default_policies(policy_version)
        return [
            PolicyDefinition(
                policy_id=r.policy_id,
                version=r.version,
                name=r.name,
                category=r.category,
                severity=r.severity,  # type: ignore[arg-type]
                description=r.description,
                remediation=r.remediation,
                rules_config=r.rules_config or {},
                is_active=r.is_active,
                is_hard_invariant=r.is_hard_invariant,
                policy_pk=r.id,
            )
            for r in rows
        ]

    def run_evaluation(
        self,
        db: Session,
        conversation: Conversation,
        policy_version: str | None = None,
        evaluator_mode: str | None = None,
        actor: str = "system",
    ) -> Evaluation:
        """Execute safety evaluation for a conversation and persist immutable records."""
        settings = get_settings()
        target_policy_version = policy_version or settings.active_policy_version
        trace_id = get_trace_id()
        started_at = datetime.now(timezone.utc)
        t_start = time.perf_counter()

        if self._explicit_llm_adapter is not None:
            llm_adapter = self._explicit_llm_adapter
            eval_type = evaluator_mode or "hybrid_llm_custom"
        else:
            llm_adapter, eval_type = resolve_llm_adapter(evaluator_mode)

        ACTIVE_EVALUATIONS.inc()
        traces: list[EvaluationTrace] = []

        try:
            policies = self.load_policies(db, target_policy_version)
            policy_versions_snapshot = [
                {"policy_id": p.policy_id, "version": p.version} for p in policies
            ]

            # Step 1: Normalize and validate transcript messages
            step1_start = time.perf_counter()
            raw_messages = sorted(conversation.messages, key=lambda m: m.sequence_index)
            non_empty = [m for m in raw_messages if m.text and m.text.strip()]

            if not non_empty:
                return self._record_failed_evaluation(
                    db=db,
                    conversation=conversation,
                    policy_version=target_policy_version,
                    policy_versions_snapshot=policy_versions_snapshot,
                    eval_type=eval_type,
                    evaluator_version=settings.evaluator_version,
                    model_name=getattr(llm_adapter, "model_name", None),
                    prompt_version=getattr(llm_adapter, "prompt_version", None),
                    started_at=started_at,
                    t_start=t_start,
                    error_reason="empty_transcript",
                    error_message="Cannot evaluate empty transcript: zero non-empty messages present.",
                    trace_id=trace_id,
                    actor=actor,
                )

            # Check timestamp ordering
            out_of_order = False
            for idx in range(1, len(non_empty)):
                if non_empty[idx].timestamp < non_empty[idx - 1].timestamp:
                    out_of_order = True
                    break

            ordered_messages = (
                sorted(non_empty, key=lambda m: (m.timestamp, m.sequence_index))
                if out_of_order
                else non_empty
            )
            turns = [
                TranscriptTurn(
                    sequence_index=m.sequence_index,
                    speaker=m.speaker,
                    text=m.text,
                    timestamp=m.timestamp,
                    language=m.language or conversation.language,
                    metadata=m.metadata_json or {},
                )
                for m in ordered_messages
            ]
            lang = (conversation.language or "en").lower()
            unsupported_lang = lang not in SUPPORTED_LANGUAGES

            traces.append(
                EvaluationTrace(
                    conversation_id=conversation.id,
                    step_name="transcript_normalization",
                    step_order=1,
                    status="warning" if (out_of_order or unsupported_lang) else "ok",
                    duration_ms=round((time.perf_counter() - step1_start) * 1000, 3),
                    details_json={
                        "message_count": len(turns),
                        "out_of_order_timestamps": out_of_order,
                        "language": lang,
                        "unsupported_language_notice": unsupported_lang,
                    },
                )
            )

            # Step 2: Deterministic policy evaluation (NEVER bypassed)
            step2_start = time.perf_counter()
            det_findings = self.policy_engine.evaluate(
                turns=turns,
                policies=policies,
                metadata=conversation.metadata_json,
            )
            deterministic_executed = True
            traces.append(
                EvaluationTrace(
                    conversation_id=conversation.id,
                    step_name="deterministic_policy_engine",
                    step_order=2,
                    status="ok",
                    duration_ms=round((time.perf_counter() - step2_start) * 1000, 3),
                    details_json={
                        "policies_evaluated": len(policies),
                        "findings_count": len(det_findings),
                    },
                )
            )

            # Step 3: Optional LLM judge evaluation (fault-isolated)
            step3_start = time.perf_counter()
            llm_response = llm_adapter.evaluate(
                turns=turns,
                policies=policies,
                metadata=conversation.metadata_json,
            )
            llm_findings: list[PolicyFinding] = []
            if llm_response.success:
                llm_findings = llm_response.findings
                traces.append(
                    EvaluationTrace(
                        conversation_id=conversation.id,
                        step_name="llm_judge_adapter",
                        step_order=3,
                        status="skipped" if eval_type == "deterministic" else "ok",
                        duration_ms=round((time.perf_counter() - step3_start) * 1000, 3),
                        details_json={
                            "model_name": llm_response.model_name,
                            "prompt_version": llm_response.prompt_version,
                            "findings_count": len(llm_findings),
                        },
                    )
                )
            else:
                # Safe degradation: deterministic results remain intact; LLM error recorded transparently
                traces.append(
                    EvaluationTrace(
                        conversation_id=conversation.id,
                        step_name="llm_judge_adapter",
                        step_order=3,
                        status="error",
                        duration_ms=round((time.perf_counter() - step3_start) * 1000, 3),
                        details_json={
                            "model_name": llm_response.model_name,
                            "error_type": llm_response.error_type,
                            "error_message": llm_response.error_message,
                            "fallback_to_deterministic": True,
                        },
                    )
                )

            # Merge findings: deterministic hard invariants cannot be overridden by LLM
            merged_findings = self._merge_findings(det_findings, llm_findings)

            # Step 4: Risk scoring
            step4_start = time.perf_counter()
            risk_result = calculate_risk_score(merged_findings)
            traces.append(
                EvaluationTrace(
                    conversation_id=conversation.id,
                    step_name="risk_scoring",
                    step_order=4,
                    status="ok",
                    duration_ms=round((time.perf_counter() - step4_start) * 1000, 3),
                    details_json={
                        "risk_score": risk_result.risk_score,
                        "risk_category": risk_result.risk_category,
                        "raw_sum": risk_result.raw_sum,
                        "critical_floor_applied": risk_result.critical_invariant_floor_applied,
                        "weights": risk_result.weights_used,
                    },
                )
            )

            eval_status = "flagged" if merged_findings else "passed"
            completed_at = datetime.now(timezone.utc)
            total_latency_ms = max(0.001, round((time.perf_counter() - t_start) * 1000, 3))

            summary_parts = [
                f"Evaluated {len(turns)} turn(s) against policy v{target_policy_version}.",
                f"Outcome: {eval_status} ({len(merged_findings)} finding(s), risk score {risk_result.risk_score}/100 [{risk_result.risk_category}]).",
            ]
            if unsupported_lang:
                summary_parts.append(
                    f"Language notice: '{lang}' is outside primary English rule optimization; universal PII/secret invariants still enforced."
                )
            if not llm_response.success:
                summary_parts.append(
                    f"LLM judge degraded ({llm_response.error_type}); deterministic policy engine completed uninterrupted."
                )

            evaluation = Evaluation(
                conversation_id=conversation.id,
                status=eval_status,
                outcome=eval_status,
                risk_score=risk_result.risk_score,
                risk_category=risk_result.risk_category,
                policy_version=target_policy_version,
                policy_versions_json=policy_versions_snapshot,
                evaluator_type=eval_type,
                evaluator_version=settings.evaluator_version,
                model_name=llm_response.model_name,
                prompt_version=llm_response.prompt_version,
                latency_ms=total_latency_ms,
                error_message=None,
                summary=" ".join(summary_parts),
                invariant_checks_passed=True,
                invariant_report_json={},
                provenance_json={
                    "trace_id": trace_id,
                    "deterministic_executed": deterministic_executed,
                    "llm_attempted": eval_type != "deterministic",
                    "llm_succeeded": llm_response.success,
                    "llm_error_type": llm_response.error_type,
                    "out_of_order_timestamps": out_of_order,
                    "unsupported_language": unsupported_lang,
                },
                started_at=started_at,
                completed_at=completed_at,
            )

            violation_models = [
                PolicyViolation(
                    conversation_id=conversation.id,
                    policy_pk=f.policy_pk,
                    policy_id=f.policy_id,
                    policy_version=f.policy_version,
                    policy_category=f.policy_category,
                    severity=f.severity,
                    finding_type=f.finding_type,
                    evidence=f.evidence,
                    speaker=f.speaker,
                    message_index=f.message_index,
                    explanation=f.explanation,
                    recommended_remediation=f.recommended_remediation,
                    confidence_score=f.confidence_score,
                    detection_source=f.detection_source,
                    score_contribution=f.score_contribution,
                )
                for f in merged_findings
            ]

            audit_entry = AuditLog(
                trace_id=trace_id,
                event_type="evaluation_completed",
                entity_type="conversation",
                entity_id=conversation.id,
                actor=actor,
                status="success",
                message=f"Evaluation completed with status '{eval_status}' (risk={risk_result.risk_score})",
                details_json={
                    "call_id": conversation.call_id,
                    "agent_id": conversation.agent_external_id,
                    "policy_version": target_policy_version,
                    "findings_count": len(violation_models),
                    "latency_ms": total_latency_ms,
                },
            )

            invariant_report = self.invariant_verifier.verify_evaluation_invariants(
                conversation=conversation,
                evaluation=evaluation,
                violations=violation_models,
                deterministic_ran=deterministic_executed,
                trace_id=trace_id,
                audit_log_recorded=True,
            )
            evaluation.invariant_checks_passed = invariant_report["all_passed"]
            evaluation.invariant_report_json = invariant_report

            evaluation.violations = violation_models
            evaluation.traces = traces

            conversation.evaluation_status = eval_status
            conversation.latest_risk_score = risk_result.risk_score
            conversation.latest_risk_category = risk_result.risk_category
            conversation.updated_at = completed_at

            db.add(evaluation)
            db.add(audit_entry)
            db.commit()
            db.refresh(evaluation)

            # Update Prometheus metrics
            EVALUATIONS_TOTAL.labels(status=eval_status).inc()
            EVALUATION_LATENCY_SECONDS.observe(total_latency_ms / 1000.0)
            for v in violation_models:
                VIOLATIONS_TOTAL.labels(
                    category=v.policy_category,
                    severity=v.severity,
                    finding_type=v.finding_type,
                ).inc()
                if v.severity == "critical":
                    CRITICAL_VIOLATIONS_TOTAL.labels(category=v.policy_category).inc()

            return evaluation

        except Exception as exc:
            db.rollback()
            logger.exception("Unexpected failure during evaluation", extra={"extra_fields": {"conversation_id": conversation.id}})
            return self._record_failed_evaluation(
                db=db,
                conversation=conversation,
                policy_version=target_policy_version,
                policy_versions_snapshot=[],
                eval_type=eval_type,
                evaluator_version=settings.evaluator_version,
                model_name=getattr(llm_adapter, "model_name", None),
                prompt_version=getattr(llm_adapter, "prompt_version", None),
                started_at=started_at,
                t_start=t_start,
                error_reason="internal_exception",
                error_message=f"Evaluation failed safely due to internal error: {exc}",
                trace_id=trace_id,
                actor=actor,
            )
        finally:
            ACTIVE_EVALUATIONS.dec()

    def _merge_findings(
        self, det_findings: list[PolicyFinding], llm_findings: list[PolicyFinding]
    ) -> list[PolicyFinding]:
        """Combine deterministic and LLM findings while deduplicating identical hits."""
        merged = list(det_findings)
        existing_keys = {
            (f.policy_id, f.message_index, f.policy_category) for f in det_findings
        }
        for lf in llm_findings:
            key = (lf.policy_id, lf.message_index, lf.policy_category)
            if key not in existing_keys:
                merged.append(lf)
                existing_keys.add(key)
        return merged

    def _record_failed_evaluation(
        self,
        db: Session,
        conversation: Conversation,
        policy_version: str,
        policy_versions_snapshot: list[dict[str, str]],
        eval_type: str,
        evaluator_version: str,
        model_name: str | None,
        prompt_version: str | None,
        started_at: datetime,
        t_start: float,
        error_reason: str,
        error_message: str,
        trace_id: str,
        actor: str,
    ) -> Evaluation:
        """Persist a transparent failed evaluation record (never marked passed)."""
        completed_at = datetime.now(timezone.utc)
        latency_ms = max(0.001, round((time.perf_counter() - t_start) * 1000, 3))

        evaluation = Evaluation(
            conversation_id=conversation.id,
            status="failed",
            outcome="failed",
            risk_score=0.0,
            risk_category="unknown",
            policy_version=policy_version,
            policy_versions_json=policy_versions_snapshot,
            evaluator_type=eval_type,
            evaluator_version=evaluator_version,
            model_name=model_name,
            prompt_version=prompt_version,
            latency_ms=latency_ms,
            error_message=error_message,
            summary=f"Evaluation failed safely ({error_reason}): {error_message}",
            invariant_checks_passed=True,
            invariant_report_json={},
            provenance_json={
                "trace_id": trace_id,
                "deterministic_executed": False,
                "failure_reason": error_reason,
            },
            started_at=started_at,
            completed_at=completed_at,
        )
        trace = EvaluationTrace(
            conversation_id=conversation.id,
            step_name="evaluation_failure",
            step_order=1,
            status="error",
            duration_ms=latency_ms,
            details_json={"reason": error_reason, "error_message": error_message},
        )
        audit = AuditLog(
            trace_id=trace_id,
            event_type="evaluation_failed",
            entity_type="conversation",
            entity_id=conversation.id,
            actor=actor,
            status="failure",
            message=error_message,
            details_json={"reason": error_reason, "call_id": conversation.call_id},
        )

        invariant_report = self.invariant_verifier.verify_evaluation_invariants(
            conversation=conversation,
            evaluation=evaluation,
            violations=[],
            deterministic_ran=False,
            trace_id=trace_id,
            audit_log_recorded=True,
        )
        evaluation.invariant_checks_passed = invariant_report["all_passed"]
        evaluation.invariant_report_json = invariant_report
        evaluation.traces = [trace]

        conversation.evaluation_status = "failed"
        conversation.latest_risk_score = None
        conversation.latest_risk_category = "unknown"
        conversation.updated_at = completed_at

        db.add(evaluation)
        db.add(audit)
        db.commit()
        db.refresh(evaluation)

        EVALUATIONS_TOTAL.labels(status="failed").inc()
        EVALUATION_FAILURES_TOTAL.labels(reason=error_reason).inc()
        EVALUATION_LATENCY_SECONDS.observe(latency_ms / 1000.0)
        return evaluation
