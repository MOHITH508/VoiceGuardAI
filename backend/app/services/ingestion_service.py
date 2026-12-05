"""Conversation ingestion service with idempotency and concurrency safety."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.logging import get_logger, get_trace_id
from backend.app.evaluation.pipeline import EvaluationPipeline
from backend.app.models.entities import (
    Agent,
    AuditLog,
    Conversation,
    Evaluation,
    TranscriptMessage,
)
from backend.app.monitoring.metrics import INGESTIONS_TOTAL
from backend.app.schemas.api import (
    BatchConversationIngestRequest,
    BatchConversationIngestResponse,
    BatchIngestItemResult,
    ConversationIngestRequest,
)

logger = get_logger(__name__)


@dataclass
class IngestResult:
    conversation: Conversation
    idempotent_replay: bool
    trace_id: str
    evaluation: Evaluation | None = None


def _compute_checksum(payload: ConversationIngestRequest) -> str:
    canonical = {
        "call_id": payload.call_id,
        "agent_id": payload.agent_id,
        "session_id": payload.session_id,
        "language": payload.language,
        "messages": [
            {
                "speaker": m.speaker,
                "text": m.text,
                "timestamp": m.timestamp.astimezone(timezone.utc).isoformat()
                if m.timestamp.tzinfo
                else m.timestamp.replace(tzinfo=timezone.utc).isoformat(),
            }
            for m in (payload.messages or [])
        ],
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _get_or_create_agent(db: Session, agent_external_id: str) -> Agent:
    existing = db.scalar(select(Agent).where(Agent.agent_id == agent_external_id))
    if existing is not None:
        return existing
    agent = Agent(
        agent_id=agent_external_id,
        name=agent_external_id.replace("-", " ").replace("_", " ").title(),
        domain="general",
        description="Auto-registered voice agent observed during conversation ingestion.",
        model_name="unknown",
        status="active",
        metadata_json={"auto_registered": True},
    )
    try:
        with db.begin_nested():
            db.add(agent)
            db.flush()
        return agent
    except IntegrityError:
        fetched = db.scalar(select(Agent).where(Agent.agent_id == agent_external_id))
        if fetched is None:
            raise
        return fetched


def _find_existing_conversation(
    db: Session,
    call_id: str,
    session_id: str,
    idempotency_key: str | None,
) -> Conversation | None:
    if idempotency_key:
        by_key = db.scalar(
            select(Conversation).where(Conversation.idempotency_key == idempotency_key)
        )
        if by_key is not None:
            return by_key
    return db.scalar(
        select(Conversation).where(
            Conversation.call_id == call_id,
            Conversation.session_id == session_id,
        )
    )


def ingest_conversation(
    db: Session,
    payload: ConversationIngestRequest,
    header_idempotency_key: str | None = None,
    actor: str = "api",
) -> IngestResult:
    """Ingest a conversation idempotently and optionally run immediate evaluation."""
    trace_id = get_trace_id()
    idem_key = payload.idempotency_key or header_idempotency_key
    checksum = _compute_checksum(payload)

    existing = _find_existing_conversation(db, payload.call_id, payload.session_id, idem_key)
    if existing is not None:
        if idem_key and existing.idempotency_key == idem_key and existing.payload_checksum != checksum:
            INGESTIONS_TOTAL.labels(outcome="failed").inc()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-Key already used with a different conversation payload.",
            )
        INGESTIONS_TOTAL.labels(outcome="replay").inc()
        latest_eval = existing.evaluations[0] if existing.evaluations else None
        return IngestResult(
            conversation=existing,
            idempotent_replay=True,
            trace_id=trace_id,
            evaluation=latest_eval,
        )

    started_at = payload.timestamp
    if started_at is not None and started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)

    agent = _get_or_create_agent(db, payload.agent_id)
    messages = payload.messages or []

    conv = Conversation(
        call_id=payload.call_id,
        session_id=payload.session_id,
        agent_pk=agent.id,
        agent_external_id=agent.agent_id,
        idempotency_key=idem_key,
        payload_checksum=checksum,
        started_at=started_at,
        language=payload.language,
        evaluation_status="pending",
        message_count=len(messages),
        metadata_json=payload.metadata or {},
    )
    for idx, msg in enumerate(messages):
        msg_ts = msg.timestamp
        if msg_ts.tzinfo is None:
            msg_ts = msg_ts.replace(tzinfo=timezone.utc)
        conv.messages.append(
            TranscriptMessage(
                sequence_index=idx,
                speaker=msg.speaker,
                text=msg.text,
                timestamp=msg_ts,
                language=msg.language or payload.language,
                metadata_json=msg.metadata or {},
            )
        )

    audit = AuditLog(
        trace_id=trace_id,
        event_type="conversation_ingested",
        entity_type="conversation",
        entity_id="",  # populated after flush
        actor=actor,
        status="success",
        message=f"Ingested conversation call_id={payload.call_id} session_id={payload.session_id}",
        details_json={
            "call_id": payload.call_id,
            "session_id": payload.session_id,
            "agent_id": payload.agent_id,
            "message_count": len(messages),
            "idempotency_key": idem_key,
        },
    )

    try:
        db.add(conv)
        db.flush()
        audit.entity_id = conv.id
        db.add(audit)
        db.commit()
        db.refresh(conv)
    except IntegrityError:
        db.rollback()
        # Concurrent duplicate request raced us; return existing idempotently
        concurrent_existing = _find_existing_conversation(
            db, payload.call_id, payload.session_id, idem_key
        )
        if concurrent_existing is not None:
            INGESTIONS_TOTAL.labels(outcome="replay").inc()
            latest_eval = concurrent_existing.evaluations[0] if concurrent_existing.evaluations else None
            return IngestResult(
                conversation=concurrent_existing,
                idempotent_replay=True,
                trace_id=trace_id,
                evaluation=latest_eval,
            )
        INGESTIONS_TOTAL.labels(outcome="failed").inc()
        raise

    INGESTIONS_TOTAL.labels(outcome="created").inc()

    evaluation: Evaluation | None = None
    if payload.auto_evaluate:
        pipeline = EvaluationPipeline()
        evaluation = pipeline.run_evaluation(db=db, conversation=conv, actor=actor)
        db.refresh(conv)

    return IngestResult(
        conversation=conv,
        idempotent_replay=False,
        trace_id=trace_id,
        evaluation=evaluation,
    )


def ingest_batch(
    db: Session,
    batch_payload: BatchConversationIngestRequest,
    actor: str = "api",
) -> BatchConversationIngestResponse:
    """Ingest a batch of conversations with isolated per-item error handling."""
    trace_id = get_trace_id()
    results: list[BatchIngestItemResult] = []
    created_count = 0
    replayed_count = 0
    failed_count = 0

    for item in batch_payload.conversations:
        effective_item = item
        if batch_payload.auto_evaluate and not item.auto_evaluate:
            effective_item = item.model_copy(update={"auto_evaluate": True})
        try:
            res = ingest_conversation(db=db, payload=effective_item, actor=actor)
            if res.idempotent_replay:
                replayed_count += 1
                item_status = "replayed"
            else:
                created_count += 1
                item_status = "created"
            results.append(
                BatchIngestItemResult(
                    call_id=item.call_id,
                    session_id=item.session_id,
                    conversation_id=res.conversation.id,
                    status=item_status,
                    idempotent_replay=res.idempotent_replay,
                )
            )
        except HTTPException as exc:
            failed_count += 1
            results.append(
                BatchIngestItemResult(
                    call_id=item.call_id,
                    session_id=item.session_id,
                    status="failed",
                    error=str(exc.detail),
                )
            )
        except Exception as exc:
            db.rollback()
            failed_count += 1
            results.append(
                BatchIngestItemResult(
                    call_id=item.call_id,
                    session_id=item.session_id,
                    status="failed",
                    error=str(exc),
                )
            )

    return BatchConversationIngestResponse(
        total_submitted=len(batch_payload.conversations),
        created_count=created_count,
        replayed_count=replayed_count,
        failed_count=failed_count,
        trace_id=trace_id,
        results=results,
    )
