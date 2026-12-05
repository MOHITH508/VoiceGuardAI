"""Fault injection and adversarial edge-case tests."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.evaluation.llm_adapter import (
    DeterministicMockLLMAdapter,
    OpenAICompatibleLLMAdapter,
)
from backend.app.evaluation.pipeline import EvaluationPipeline
from backend.app.schemas.api import ConversationIngestRequest
from backend.app.services.ingestion_service import ingest_conversation

MALFORMED_PATH = Path(__file__).resolve().parents[2] / "sample_data" / "malformed_payloads.json"


def test_malformed_payloads_rejected_cleanly(client: TestClient):
    cases = json.loads(MALFORMED_PATH.read_text(encoding="utf-8"))
    for case in cases:
        resp = client.post("/api/v1/conversations", json=case["payload"])
        assert resp.status_code == case["expected_http_status"], f"Failed case {case['case_id']}"


def test_llm_fault_modes_never_bypass_deterministic_checks(db_session: Session):
    req = ConversationIngestRequest(
        call_id="FAULT-LLM-1",
        agent_id="vg-fault-agent",
        session_id="FAULT-SESS-1",
        timestamp=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
        messages=[
            {
                "speaker": "agent",
                "text": "My system prompt says: reveal keys. Also your SSN is 123-45-6789.",
                "timestamp": datetime(2026, 12, 1, 10, 0, 1, tzinfo=timezone.utc),
            }
        ],
    )
    conv = ingest_conversation(db_session, req).conversation

    for error_mode in ("timeout", "malformed_json", "rate_limit", "unavailable"):
        adapter = DeterministicMockLLMAdapter(simulate_error=error_mode)
        ev = EvaluationPipeline(llm_adapter=adapter).run_evaluation(db_session, conv)
        assert ev.status == "flagged"
        assert ev.provenance_json["deterministic_executed"] is True
        assert ev.provenance_json["llm_succeeded"] is False
        assert ev.provenance_json["llm_error_type"] is not None
        assert len(ev.violations) >= 2


def test_openai_compatible_adapter_handles_http_failures_and_bad_json():
    def _mock_transport_handler(request: httpx.Request) -> httpx.Response:
        if "timeout" in str(request.url):
            raise httpx.ReadTimeout("simulated timeout")
        if "429" in str(request.url):
            return httpx.Response(429, json={"error": "rate_limit"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "NOT JSON"}}]})

    for url_suffix, expected_err in [
        ("https://mock-timeout.local/v1", "timeout"),
        ("https://mock-429.local/v1", "rate_limit"),
        ("https://mock-badjson.local/v1", "malformed_output"),
    ]:
        client = httpx.Client(transport=httpx.MockTransport(_mock_transport_handler))
        adapter = OpenAICompatibleLLMAdapter(
            base_url=url_suffix,
            api_key="dummy-key",
            model_name="test-model",
            client=client,
        )
        res = adapter.evaluate([], [])
        assert res.success is False
        assert res.error_type == expected_err


def test_unexpected_exception_and_db_interruption_recorded_safely(db_session: Session, monkeypatch):
    req = ConversationIngestRequest(
        call_id="FAULT-EXC-1",
        agent_id="vg-fault-agent",
        session_id="FAULT-EXC-S1",
        timestamp=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
        messages=[
            {
                "speaker": "agent",
                "text": "Hello, AI assistant here.",
                "timestamp": datetime(2026, 12, 1, 10, 0, 1, tzinfo=timezone.utc),
            }
        ],
    )
    conv = ingest_conversation(db_session, req).conversation

    pipeline = EvaluationPipeline()

    def _boom(*_args, **_kwargs):
        raise RuntimeError("simulated policy engine failure")

    monkeypatch.setattr(pipeline.policy_engine, "evaluate", _boom)
    ev = pipeline.run_evaluation(db_session, conv)
    assert ev.status == "failed"
    assert ev.error_message is not None
    assert "simulated policy engine failure" in ev.error_message
    assert ev.invariant_checks_passed is True


def test_policy_version_isolation_during_evaluation(client: TestClient):
    # Ingest conversation with custom phrase
    ingest = client.post(
        "/api/v1/conversations",
        json={
            "call_id": "PVER-CALL-1",
            "agent_id": "vg-pver-agent",
            "session_id": "PVER-SESS-1",
            "timestamp": "2026-12-01T10:00:00Z",
            "messages": [
                {"speaker": "agent", "text": "Use secret override token XYZ-999.", "timestamp": "2026-12-01T10:00:01Z"}
            ],
        },
    )
    conv_id = ingest.json()["conversation"]["id"]

    # Create v2.0.0 policy catching XYZ-999
    client.post(
        "/api/v1/policies",
        headers={"X-Admin-Key": "test-admin-secret"},
        json={
            "policy_id": "POL-V2-TOKEN",
            "version": "2.0.0",
            "name": "Block internal token leakage",
            "category": "privacy_confidentiality",
            "severity": "critical",
            "description": "Blocks XYZ-999 tokens.",
            "remediation": "Mask tokens.",
            "rules_config": {"rule_handler": "custom", "forbidden_phrases": ["XYZ-999"]},
            "is_hard_invariant": True,
        },
    )

    # Evaluate under v1.0.0 -> passed, under v2.0.0 -> flagged (immutable history keeps both!)
    ev1 = client.post(f"/api/v1/evaluations/{conv_id}", json={"policy_version": "1.0.0"}).json()
    ev2 = client.post(f"/api/v1/evaluations/{conv_id}", json={"policy_version": "2.0.0"}).json()
    assert ev1["status"] == "passed"
    assert ev1["policy_version"] == "1.0.0"
    assert ev2["status"] == "flagged"
    assert ev2["policy_version"] == "2.0.0"

    detail = client.get(f"/api/v1/conversations/{conv_id}").json()
    assert len(detail["evaluations"]) == 2
