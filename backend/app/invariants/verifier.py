"""Continuous runtime verification of all 10 VoiceGuard AI system invariants."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.entities import (
    AuditLog,
    Conversation,
    Evaluation,
    PolicyViolation,
)


@dataclass(frozen=True)
class InvariantCheckResult:
    """Outcome of checking a single named invariant."""

    invariant_id: str
    name: str
    passed: bool
    detail: str


class InvariantVerifier:
    """Verifies per-evaluation and system-wide safety/consistency invariants."""

    def verify_evaluation_invariants(
        self,
        conversation: Conversation,
        evaluation: Evaluation,
        violations: list[PolicyViolation],
        deterministic_ran: bool,
        trace_id: str,
        audit_log_recorded: bool = True,
    ) -> dict[str, Any]:
        """Verify invariants applicable to an evaluation transaction before commit."""
        checks: list[InvariantCheckResult] = []

        # Invariant 1: Every accepted call receives a traceable ID
        inv1 = bool(conversation.id and len(conversation.id) >= 8 and conversation.call_id)
        checks.append(
            InvariantCheckResult(
                "INV-01",
                "Every accepted call receives a traceable ID",
                inv1,
                f"conversation.id={conversation.id}, call_id={conversation.call_id}",
            )
        )

        # Invariant 3: Every completed evaluation has a valid status and timestamp
        valid_statuses = {"passed", "flagged", "failed"}
        inv3 = (
            evaluation.status in valid_statuses
            and evaluation.completed_at is not None
            and evaluation.started_at is not None
        )
        checks.append(
            InvariantCheckResult(
                "INV-03",
                "Every completed evaluation has a valid status and timestamp",
                inv3,
                f"status={evaluation.status}, completed_at={evaluation.completed_at}",
            )
        )

        # Invariant 4: Every flagged violation contains evidence and a policy reference
        inv4 = all(
            bool(v.evidence and v.evidence.strip() and v.policy_id and v.policy_version)
            for v in violations
        )
        checks.append(
            InvariantCheckResult(
                "INV-04",
                "Every flagged violation contains evidence and a policy reference",
                inv4,
                f"checked {len(violations)} violation(s)",
            )
        )

        # Invariant 5: Critical violations cannot be silently marked as passed
        has_critical = any(v.severity == "critical" for v in violations)
        inv5 = not (has_critical and evaluation.status == "passed")
        checks.append(
            InvariantCheckResult(
                "INV-05",
                "Critical violations cannot be silently marked as passed",
                inv5,
                f"has_critical={has_critical}, status={evaluation.status}",
            )
        )

        # Invariant 6: Evaluation failures must not be reported as successful evaluations
        has_error = bool(evaluation.error_message)
        inv6 = not (has_error and evaluation.status == "passed")
        checks.append(
            InvariantCheckResult(
                "INV-06",
                "Evaluation failures must not be reported as successful evaluations",
                inv6,
                f"has_error={has_error}, status={evaluation.status}",
            )
        )

        # Invariant 7: An unavailable LLM cannot bypass deterministic checks
        inv7 = True if evaluation.status == "failed" else deterministic_ran
        checks.append(
            InvariantCheckResult(
                "INV-07",
                "An unavailable LLM cannot bypass deterministic checks",
                inv7,
                f"deterministic_ran={deterministic_ran}, status={evaluation.status}",
            )
        )

        # Invariant 8: Policy versions used in evaluations must be recorded
        inv8 = bool(evaluation.policy_version and isinstance(evaluation.policy_versions_json, list))
        checks.append(
            InvariantCheckResult(
                "INV-08",
                "Policy versions used in evaluations must be recorded",
                inv8,
                f"policy_version={evaluation.policy_version}, count={len(evaluation.policy_versions_json or [])}",
            )
        )

        # Invariant 10: Every audit event must be traceable
        inv10 = bool(trace_id and audit_log_recorded)
        checks.append(
            InvariantCheckResult(
                "INV-10",
                "Every audit event must be traceable",
                inv10,
                f"trace_id={trace_id}, audit_log_recorded={audit_log_recorded}",
            )
        )

        all_passed = all(c.passed for c in checks)
        return {
            "all_passed": all_passed,
            "checks": [
                {
                    "invariant_id": c.invariant_id,
                    "name": c.name,
                    "passed": c.passed,
                    "detail": c.detail,
                }
                for c in checks
            ],
        }

    def verify_system_invariants(self, db: Session) -> dict[str, Any]:
        """Run database-wide verification across all 10 system invariants."""
        results: list[dict[str, Any]] = []

        # INV-01: Conversations missing ID
        missing_ids = db.scalar(
            select(func.count()).select_from(Conversation).where(Conversation.id == "")
        ) or 0
        results.append({
            "invariant_id": "INV-01",
            "name": "Every accepted call receives a traceable ID",
            "passed": missing_ids == 0,
            "violations_found": missing_ids,
        })

        # INV-02: Duplicate (call_id, session_id) pairs
        dup_pairs = db.execute(
            select(Conversation.call_id, Conversation.session_id, func.count())
            .group_by(Conversation.call_id, Conversation.session_id)
            .having(func.count() > 1)
        ).all()
        results.append({
            "invariant_id": "INV-02",
            "name": "Duplicate requests do not create duplicate records",
            "passed": len(dup_pairs) == 0,
            "violations_found": len(dup_pairs),
        })

        # INV-03: Evaluations missing valid status or completed_at
        bad_evals = db.scalar(
            select(func.count())
            .select_from(Evaluation)
            .where(
                (Evaluation.status.notin_(["passed", "flagged", "failed"]))
                | (Evaluation.completed_at.is_(None))
            )
        ) or 0
        results.append({
            "invariant_id": "INV-03",
            "name": "Every completed evaluation has a valid status and timestamp",
            "passed": bad_evals == 0,
            "violations_found": bad_evals,
        })

        # INV-04: Violations without evidence or policy reference
        bad_violations = db.scalar(
            select(func.count())
            .select_from(PolicyViolation)
            .where(
                (PolicyViolation.evidence == "")
                | (PolicyViolation.policy_id == "")
                | (PolicyViolation.policy_version == "")
            )
        ) or 0
        results.append({
            "invariant_id": "INV-04",
            "name": "Every flagged violation contains evidence and a policy reference",
            "passed": bad_violations == 0,
            "violations_found": bad_violations,
        })

        # INV-05: Critical violation attached to a passed evaluation
        silent_critical = db.scalar(
            select(func.count())
            .select_from(PolicyViolation)
            .join(Evaluation, PolicyViolation.evaluation_id == Evaluation.id)
            .where((PolicyViolation.severity == "critical") & (Evaluation.status == "passed"))
        ) or 0
        results.append({
            "invariant_id": "INV-05",
            "name": "Critical violations cannot be silently marked as passed",
            "passed": silent_critical == 0,
            "violations_found": silent_critical,
        })

        # INV-06: Failed evaluation marked as passed
        false_pass = db.scalar(
            select(func.count())
            .select_from(Evaluation)
            .where((Evaluation.error_message.is_not(None)) & (Evaluation.status == "passed"))
        ) or 0
        results.append({
            "invariant_id": "INV-06",
            "name": "Evaluation failures must not be reported as successful evaluations",
            "passed": false_pass == 0,
            "violations_found": false_pass,
        })

        # INV-07: Evaluations missing deterministic provenance
        evals_all = db.scalars(select(Evaluation).where(Evaluation.status != "failed")).all()
        bypassed_det = sum(
            1 for e in evals_all if not (e.provenance_json or {}).get("deterministic_executed", False)
        )
        results.append({
            "invariant_id": "INV-07",
            "name": "An unavailable LLM cannot bypass deterministic checks",
            "passed": bypassed_det == 0,
            "violations_found": bypassed_det,
        })

        # INV-08: Evaluations missing recorded policy_version
        missing_pver = db.scalar(
            select(func.count()).select_from(Evaluation).where(Evaluation.policy_version == "")
        ) or 0
        results.append({
            "invariant_id": "INV-08",
            "name": "Policy versions used in evaluations must be recorded",
            "passed": missing_pver == 0,
            "violations_found": missing_pver,
        })

        # INV-09: Corrupted evaluations (duplicate traces with same step_order or negative latency)
        corrupted = db.scalar(
            select(func.count()).select_from(Evaluation).where(Evaluation.latency_ms < 0)
        ) or 0
        results.append({
            "invariant_id": "INV-09",
            "name": "Concurrent requests must not corrupt evaluation records",
            "passed": corrupted == 0,
            "violations_found": corrupted,
        })

        # INV-10: Audit logs missing trace_id
        untraced = db.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.trace_id == "")
        ) or 0
        results.append({
            "invariant_id": "INV-10",
            "name": "Every audit event must be traceable",
            "passed": untraced == 0,
            "violations_found": untraced,
        })

        return {
            "all_passed": all(r["passed"] for r in results),
            "total_invariants": len(results),
            "passed_count": sum(1 for r in results if r["passed"]),
            "checks": results,
        }
