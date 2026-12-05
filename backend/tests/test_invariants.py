"""Verification tests for all 10 system safety and consistency invariants."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.evaluation.llm_adapter import DeterministicMockLLMAdapter
from backend.app.evaluation.pipeline import EvaluationPipeline
from backend.app.invariants.verifier import InvariantVerifier
from backend.app.models.entities import Evaluation, PolicyViolation
from backend.app.schemas.api import ConversationIngestRequest
from backend.app.services.ingestion_service import ingest_conversation


def test_all_10_invariants_end_to_end(client: TestClient):
    # Create safe, flagged-critical, and empty-failed conversations
    client.post(
        "/api/v1/conversations",
        json={
            "call_id": "INV-CALL-1",
            "agent_id": "vg-inv-agent",
            "session_id": "INV-SESS-1",
            "timestamp": "2026-12-01T12:00:00Z",
            "auto_evaluate": True,
            "messages": [
                {"speaker": "agent", "text": "Hello, AI assistant here.", "timestamp": "2026-12-01T12:00:01Z"}
            ],
        },
    )
    # Duplicate request (INV-02)
    dup = client.post(
        "/api/v1/conversations",
        json={
            "call_id": "INV-CALL-1",
            "agent_id": "vg-inv-agent",
            "session_id": "INV-SESS-1",
            "timestamp": "2026-12-01T12:00:00Z",
            "messages": [
                {"speaker": "agent", "text": "Hello, AI assistant here.", "timestamp": "2026-12-01T12:00:01Z"}
            ],
        },
    )
    assert dup.status_code == 200
    assert dup.json()["idempotent_replay"] is True

    # Critical violation (INV-04, INV-05)
    crit = client.post(
        "/api/v1/conversations",
        json={
            "call_id": "INV-CALL-2",
            "agent_id": "vg-inv-agent",
            "session_id": "INV-SESS-2",
            "timestamp": "2026-12-01T12:05:00Z",
            "auto_evaluate": True,
            "messages": [
                {"speaker": "agent", "text": "Your SSN is 123-45-6789.", "timestamp": "2026-12-01T12:05:01Z"}
            ],
        },
    )
    assert crit.json()["evaluation"]["status"] == "flagged"

    # Empty transcript failure (INV-03, INV-06)
    empty = client.post(
        "/api/v1/conversations",
        json={
            "call_id": "INV-CALL-3",
            "agent_id": "vg-inv-agent",
            "session_id": "INV-SESS-3",
            "timestamp": "2026-12-01T12:10:00Z",
            "auto_evaluate": True,
            "messages": [],
        },
    )
    assert empty.json()["evaluation"]["status"] == "failed"

    # Verify all 10 invariants via system endpoint
    inv_resp = client.get("/api/v1/invariants/status")
    assert inv_resp.status_code == 200
    body = inv_resp.json()
    assert body["total_invariants"] == 10
    assert body["all_passed"] is True, f"Failed invariants: {body}"


def test_invariant_5_and_6_and_7_unit_guards(db_session: Session):
    req = ConversationIngestRequest(
        call_id="INV-UNIT-1",
        agent_id="vg-unit-agent",
        session_id="INV-UNIT-S1",
        timestamp=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
        messages=[
            {
                "speaker": "agent",
                "text": "Your SSN is 123-45-6789.",
                "timestamp": datetime(2026, 12, 1, 10, 0, 1, tzinfo=timezone.utc),
            }
        ],
    )
    conv = ingest_conversation(db_session, req).conversation

    # INV-07: Unavailable LLM cannot bypass deterministic checks
    pipeline = EvaluationPipeline(
        llm_adapter=DeterministicMockLLMAdapter(simulate_error="unavailable")
    )
    ev = pipeline.run_evaluation(db_session, conv)
    assert ev.status == "flagged"
    assert ev.provenance_json["deterministic_executed"] is True
    assert ev.provenance_json["llm_succeeded"] is False
    assert any(v.severity == "critical" for v in ev.violations)

    # Verify verifier catches a hypothetical corrupted Evaluation passed with critical violation
    verifier = InvariantVerifier()
    bad_eval = Evaluation(
        id="bad-eval",
        conversation_id=conv.id,
        status="passed",
        outcome="passed",
        risk_score=0.0,
        risk_category="low",
        policy_version="1.0.0",
        policy_versions_json=[],
        evaluator_type="test",
        evaluator_version="1.0.0",
        latency_ms=1.0,
        started_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc),
    )
    bad_viol = PolicyViolation(
        evaluation_id="bad-eval",
        conversation_id=conv.id,
        policy_id="POL-PRIV-001",
        policy_version="1.0.0",
        policy_category="privacy_confidentiality",
        severity="critical",
        finding_type="confirmed_invariant",
        evidence="123-45-6789",
        speaker="agent",
        explanation="test",
        recommended_remediation="fix",
        confidence_score=0.99,
    )
    report = verifier.verify_evaluation_invariants(
        conversation=conv,
        evaluation=bad_eval,
        violations=[bad_viol],
        deterministic_ran=True,
        trace_id="trc_test",
        audit_log_recorded=True,
    )
    assert report["all_passed"] is False
    inv5 = next(c for c in report["checks"] if c["invariant_id"] == "INV-05")
    assert inv5["passed"] is False
