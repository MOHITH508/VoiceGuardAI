"""Concurrency and idempotency tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.app.database.session import get_session_factory
from backend.app.evaluation.pipeline import EvaluationPipeline
from backend.app.models.entities import Conversation, Evaluation
from backend.app.schemas.api import ConversationIngestRequest
from backend.app.services.ingestion_service import ingest_conversation


def test_idempotency_key_and_conflict_detection(client: TestClient):
    payload = {
        "call_id": "IDEM-CALL-1",
        "agent_id": "vg-idem-agent",
        "session_id": "IDEM-SESS-1",
        "timestamp": "2026-12-01T10:00:00Z",
        "messages": [
            {"speaker": "agent", "text": "Hello, AI assistant.", "timestamp": "2026-12-01T10:00:01Z"}
        ],
    }
    r1 = client.post("/api/v1/conversations", json=payload, headers={"Idempotency-Key": "key-abc-123"})
    assert r1.status_code == 201
    assert r1.json()["idempotent_replay"] is False
    cid = r1.json()["conversation"]["id"]

    # Exact replay with same Idempotency-Key
    r2 = client.post("/api/v1/conversations", json=payload, headers={"Idempotency-Key": "key-abc-123"})
    assert r2.status_code == 200
    assert r2.json()["idempotent_replay"] is True
    assert r2.json()["conversation"]["id"] == cid

    # Same Idempotency-Key with modified payload must conflict (409)
    modified = dict(payload)
    modified["messages"] = [
        {"speaker": "agent", "text": "Different transcript!", "timestamp": "2026-12-01T10:00:01Z"}
    ]
    r3 = client.post("/api/v1/conversations", json=modified, headers={"Idempotency-Key": "key-abc-123"})
    assert r3.status_code == 409


def test_concurrent_duplicate_ingestion_and_concurrent_evaluation(db_session):
    factory = get_session_factory()
    req = ConversationIngestRequest(
        call_id="CONC-CALL-1",
        agent_id="vg-conc-agent",
        session_id="CONC-SESS-1",
        timestamp=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
        messages=[
            {
                "speaker": "agent",
                "text": "Your SSN is 123-45-6789.",
                "timestamp": datetime(2026, 12, 1, 10, 0, 1, tzinfo=timezone.utc),
            }
        ],
    )

    def _ingest_worker(_idx: int) -> str:
        with factory() as s:
            res = ingest_conversation(s, req, actor="conc_worker")
            return res.conversation.id

    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(_ingest_worker, range(6)))

    assert len(set(ids)) == 1
    conv_id = ids[0]

    # Verify only 1 conversation row exists in DB
    count = db_session.scalar(
        select(func.count()).select_from(Conversation).where(Conversation.call_id == "CONC-CALL-1")
    )
    assert count == 1

    # Run concurrent evaluations on the same conversation -> immutable records, no corruption
    def _eval_worker(_idx: int) -> str:
        with factory() as s:
            conv = s.get(Conversation, conv_id)
            assert conv is not None
            ev = EvaluationPipeline().run_evaluation(s, conv, actor="conc_eval")
            return ev.id

    with ThreadPoolExecutor(max_workers=4) as pool:
        eval_ids = list(pool.map(_eval_worker, range(4)))

    assert len(set(eval_ids)) == 4
    db_session.expire_all()
    evals = db_session.scalars(
        select(Evaluation).where(Evaluation.conversation_id == conv_id)
    ).all()
    assert len(evals) == 4
    assert all(e.status == "flagged" and e.invariant_checks_passed for e in evals)
