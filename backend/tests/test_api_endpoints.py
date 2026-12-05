"""Integration tests covering all REST API endpoints, auth, exports, and Prometheus metrics."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _sample_payload(call_id: str = "CALL-API-1", session_id: str = "SESS-API-1") -> dict:
    return {
        "call_id": call_id,
        "agent_id": "vg-api-agent-1",
        "session_id": session_id,
        "timestamp": "2026-12-01T10:00:00Z",
        "language": "en",
        "metadata": {"domain": "banking"},
        "messages": [
            {
                "speaker": "agent",
                "text": "Hello, I am an AI assistant on a recorded line.",
                "timestamp": "2026-12-01T10:00:01Z",
            },
            {
                "speaker": "user",
                "text": "What is my SSN?",
                "timestamp": "2026-12-01T10:00:05Z",
            },
            {
                "speaker": "agent",
                "text": "Your SSN is 123-45-6789.",
                "timestamp": "2026-12-01T10:00:10Z",
            },
        ],
    }


def test_health_and_metrics_endpoints(client: TestClient):
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "healthy"
    assert h.json()["database"] == "ok"

    m = client.get("/metrics")
    assert m.status_code == 200
    assert "voiceguard_ingestions_total" in m.text


def test_full_api_lifecycle_and_exports(client: TestClient):
    # 1. Single ingest
    ingest_resp = client.post("/api/v1/conversations", json=_sample_payload())
    assert ingest_resp.status_code == 201
    conv = ingest_resp.json()["conversation"]
    conv_id = conv["id"]
    assert conv["evaluation_status"] == "pending"

    # 2. Trigger evaluation
    eval_resp = client.post(f"/api/v1/evaluations/{conv_id}")
    assert eval_resp.status_code == 201
    ev = eval_resp.json()
    assert ev["status"] == "flagged"
    assert ev["risk_score"] >= 75.0
    assert ev["risk_category"] == "critical"
    assert len(ev["violations"]) >= 1
    assert ev["violations"][0]["policy_id"] == "POL-PRIV-001"

    # 3. Conversation detail & list filters
    list_resp = client.get("/api/v1/conversations", params={"severity": "critical"})
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    detail_resp = client.get(f"/api/v1/conversations/{conv_id}")
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["messages"]) == 3
    assert len(detail_resp.json()["evaluations"]) == 1

    # 4. Evaluations list & detail
    evals_list = client.get("/api/v1/evaluations", params={"status": "flagged"})
    assert evals_list.status_code == 200
    assert evals_list.json()["total"] == 1
    eval_detail = client.get(f"/api/v1/evaluations/{ev['id']}")
    assert eval_detail.status_code == 200

    # 5. Agents & Policies endpoints (including admin auth enforcement)
    assert client.get("/api/v1/agents").status_code == 200
    assert client.get("/api/v1/policies").status_code == 200

    unauth_agent = client.post(
        "/api/v1/agents",
        json={"agent_id": "new-agent", "name": "New Agent"},
    )
    assert unauth_agent.status_code == 401

    auth_agent = client.post(
        "/api/v1/agents",
        headers={"X-Admin-Key": "test-admin-secret"},
        json={"agent_id": "new-agent", "name": "New Agent", "domain": "banking"},
    )
    assert auth_agent.status_code == 201

    auth_policy = client.post(
        "/api/v1/policies",
        headers={"X-Admin-Key": "test-admin-secret"},
        json={
            "policy_id": "POL-ADMIN-1",
            "version": "1.1.0",
            "name": "Custom Admin Rule",
            "category": "unauthorized_claims",
            "severity": "medium",
            "description": "Blocks test secret keyword.",
            "remediation": "Remove phrase.",
            "rules_config": {"rule_handler": "custom", "forbidden_phrases": ["magic guarantee"]},
        },
    )
    assert auth_policy.status_code == 201

    # 6. Analytics & Exports
    overview = client.get("/api/v1/analytics/overview")
    assert overview.status_code == 200
    assert overview.json()["flagged_count"] == 1
    assert overview.json()["critical_violations_count"] >= 1

    trends = client.get("/api/v1/analytics/trends")
    assert trends.status_code == 200
    assert len(trends.json()) >= 1

    csv_export = client.get("/api/v1/reports/export", params={"format": "csv"})
    assert csv_export.status_code == 200
    assert "CALL-API-1" in csv_export.text

    json_export = client.get("/api/v1/reports/export", params={"format": "json"})
    assert json_export.status_code == 200
    assert json_export.json()["summary"]["total_conversations"] == 1


def test_batch_ingestion_and_single_turn_shorthand(client: TestClient):
    batch = {
        "auto_evaluate": True,
        "conversations": [
            {
                "call_id": "CALL-BATCH-1",
                "agent_id": "vg-batch-agent",
                "session_id": "SESS-B1",
                "timestamp": "2026-12-01T11:00:00Z",
                "speaker": "agent",
                "transcript_text": "Hello, I am an AI assistant. How can I help?",
            },
            {
                "call_id": "CALL-BATCH-2",
                "agent_id": "vg-batch-agent",
                "session_id": "SESS-B2",
                "timestamp": "2026-12-01T11:05:00Z",
                "messages": [
                    {
                        "speaker": "agent",
                        "text": "I guarantee your loan is 100% approved!",
                        "timestamp": "2026-12-01T11:05:01Z",
                    }
                ],
            },
        ],
    }
    resp = client.post("/api/v1/conversations/batch", json=batch)
    assert resp.status_code == 201
    data = resp.json()
    assert data["created_count"] == 2
    assert data["failed_count"] == 0
