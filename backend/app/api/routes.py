"""FastAPI v1 REST endpoints for VoiceGuard AI."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.logging import get_trace_id
from backend.app.core.security import require_admin_key
from backend.app.database.session import check_db_health, get_db
from backend.app.evaluation.pipeline import EvaluationPipeline
from backend.app.invariants.verifier import InvariantVerifier
from backend.app.models.entities import (
    Agent,
    AuditLog,
    Conversation,
    Evaluation,
    Policy,
    PolicyViolation,
)
from backend.app.schemas.api import (
    AgentCreateRequest,
    AgentOut,
    BatchConversationIngestRequest,
    BatchConversationIngestResponse,
    ConversationDetailOut,
    ConversationIngestRequest,
    ConversationIngestResponse,
    ConversationSummaryOut,
    EvaluationOut,
    HealthOut,
    OverviewAnalyticsOut,
    PaginatedConversationsOut,
    PaginatedEvaluationsOut,
    PaginatedViolationsOut,
    PolicyCreateRequest,
    PolicyOut,
    PolicyViolationOut,
    TrendPointOut,
    TriggerEvaluationRequest,
)
from backend.app.services.ingestion_service import ingest_batch, ingest_conversation
from backend.app.services.policy_service import create_policy
from backend.app.services.reporting_service import (
    build_export_report,
    get_agent_summaries,
    get_overview_analytics,
    get_trends,
)

api_router = APIRouter()
root_router = APIRouter()


@root_router.get("/health", response_model=HealthOut, tags=["System"])
def health_check(db: Session = Depends(get_db)) -> HealthOut:
    """Verify service and database readiness."""
    settings = get_settings()
    db_status = "ok"
    try:
        check_db_health(db)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database health check failed: {exc}",
        ) from exc

    return HealthOut(
        status="healthy",
        database=db_status,
        app_version=settings.app_version,
        active_policy_version=settings.active_policy_version,
        llm_provider=settings.llm_provider,
        timestamp=datetime.now(timezone.utc),
    )


@api_router.post(
    "/conversations",
    response_model=ConversationIngestResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Conversations"],
)
def ingest_single_conversation(
    payload: ConversationIngestRequest,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> ConversationIngestResponse:
    """Ingest a single voice-agent conversation transcript idempotently."""
    result = ingest_conversation(
        db=db,
        payload=payload,
        header_idempotency_key=idempotency_key,
        actor="api",
    )
    if result.idempotent_replay:
        response.status_code = status.HTTP_200_OK
    return ConversationIngestResponse(
        conversation=ConversationSummaryOut.model_validate(result.conversation),
        idempotent_replay=result.idempotent_replay,
        trace_id=result.trace_id,
        evaluation=EvaluationOut.model_validate(result.evaluation) if result.evaluation else None,
    )


@api_router.post(
    "/conversations/batch",
    response_model=BatchConversationIngestResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Conversations"],
)
def ingest_batch_conversations(
    payload: BatchConversationIngestRequest,
    db: Session = Depends(get_db),
) -> BatchConversationIngestResponse:
    """Ingest a batch of conversations with per-item idempotency."""
    return ingest_batch(db=db, batch_payload=payload, actor="api")


@api_router.get(
    "/conversations",
    response_model=PaginatedConversationsOut,
    tags=["Conversations"],
)
def list_conversations(
    agent_id: str | None = Query(default=None),
    call_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
    search: str | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedConversationsOut:
    """List ingested conversations with filtering and pagination."""
    query = select(Conversation)
    if agent_id:
        query = query.where(Conversation.agent_external_id == agent_id)
    if call_id:
        query = query.where(Conversation.call_id.ilike(f"%{call_id}%"))
    if status_filter:
        query = query.where(Conversation.evaluation_status == status_filter)
    if search:
        pattern = f"%{search}%"
        query = query.where(
            (Conversation.call_id.ilike(pattern))
            | (Conversation.session_id.ilike(pattern))
            | (Conversation.agent_external_id.ilike(pattern))
        )
    if start_date:
        sd = start_date if start_date.tzinfo else start_date.replace(tzinfo=timezone.utc)
        query = query.where(Conversation.started_at >= sd)
    if end_date:
        ed = end_date if end_date.tzinfo else end_date.replace(tzinfo=timezone.utc)
        query = query.where(Conversation.started_at <= ed)
    if severity:
        conv_with_sev = select(PolicyViolation.conversation_id).where(
            PolicyViolation.severity == severity
        )
        query = query.where(Conversation.id.in_(conv_with_sev))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Conversation.started_at.desc(), Conversation.created_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return PaginatedConversationsOut(
        items=[ConversationSummaryOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@api_router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailOut,
    tags=["Conversations"],
)
def get_conversation_detail(
    conversation_id: str,
    db: Session = Depends(get_db),
) -> ConversationDetailOut:
    """Retrieve a conversation with full transcript messages, evaluations, and violations."""
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return ConversationDetailOut.model_validate(conv)


@api_router.post(
    "/evaluations/{conversation_id}",
    response_model=EvaluationOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Evaluations"],
)
def trigger_evaluation(
    conversation_id: str,
    request: TriggerEvaluationRequest | None = None,
    db: Session = Depends(get_db),
) -> EvaluationOut:
    """Run safety evaluation pipeline on an ingested conversation."""
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    pipeline = EvaluationPipeline()
    evaluation = pipeline.run_evaluation(
        db=db,
        conversation=conv,
        policy_version=request.policy_version if request else None,
        evaluator_mode=request.evaluator_mode if request else None,
        actor="api",
    )
    return EvaluationOut.model_validate(evaluation)


@api_router.get(
    "/evaluations",
    response_model=PaginatedEvaluationsOut,
    tags=["Evaluations"],
)
def list_evaluations(
    conversation_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    policy_version: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedEvaluationsOut:
    """List immutable evaluation history records."""
    query = select(Evaluation)
    if conversation_id:
        query = query.where(Evaluation.conversation_id == conversation_id)
    if status_filter:
        query = query.where(Evaluation.status == status_filter)
    if policy_version:
        query = query.where(Evaluation.policy_version == policy_version)
    if agent_id:
        conv_ids = select(Conversation.id).where(Conversation.agent_external_id == agent_id)
        query = query.where(Evaluation.conversation_id.in_(conv_ids))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(Evaluation.created_at.desc()).offset(offset).limit(limit)
    ).all()
    return PaginatedEvaluationsOut(
        items=[EvaluationOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@api_router.get(
    "/evaluations/{evaluation_id}",
    response_model=EvaluationOut,
    tags=["Evaluations"],
)
def get_evaluation_detail(
    evaluation_id: str,
    db: Session = Depends(get_db),
) -> EvaluationOut:
    """Get a single evaluation record with findings and traces."""
    ev = db.get(Evaluation, evaluation_id)
    if ev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation not found.")
    return EvaluationOut.model_validate(ev)


@api_router.get(
    "/violations",
    response_model=PaginatedViolationsOut,
    tags=["Violations"],
)
def list_violations(
    severity: str | None = Query(default=None),
    category: str | None = Query(default=None),
    finding_type: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedViolationsOut:
    """List detected policy violations across evaluations."""
    query = select(PolicyViolation)
    if severity:
        query = query.where(PolicyViolation.severity == severity)
    if category:
        query = query.where(PolicyViolation.policy_category == category)
    if finding_type:
        query = query.where(PolicyViolation.finding_type == finding_type)
    if agent_id:
        conv_ids = select(Conversation.id).where(Conversation.agent_external_id == agent_id)
        query = query.where(PolicyViolation.conversation_id.in_(conv_ids))
    if search:
        pattern = f"%{search}%"
        query = query.where(
            (PolicyViolation.evidence.ilike(pattern))
            | (PolicyViolation.explanation.ilike(pattern))
            | (PolicyViolation.policy_id.ilike(pattern))
        )

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(PolicyViolation.created_at.desc()).offset(offset).limit(limit)
    ).all()
    return PaginatedViolationsOut(
        items=[PolicyViolationOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@api_router.get("/agents", response_model=list[AgentOut], tags=["Agents"])
def list_agents(db: Session = Depends(get_db)) -> list[AgentOut]:
    """List voice agents and their aggregated safety metrics."""
    return get_agent_summaries(db)


@api_router.post(
    "/agents",
    response_model=AgentOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Agents"],
)
def register_agent(
    payload: AgentCreateRequest,
    actor: str = Depends(require_admin_key),
    db: Session = Depends(get_db),
) -> AgentOut:
    """Register a new voice agent (admin authenticated)."""
    existing = db.scalar(select(Agent).where(Agent.agent_id == payload.agent_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Agent '{payload.agent_id}' already exists.",
        )
    agent = Agent(
        agent_id=payload.agent_id,
        name=payload.name,
        domain=payload.domain,
        description=payload.description,
        model_name=payload.model_name,
        status=payload.status,
        metadata_json=payload.metadata,
    )
    db.add(agent)
    db.flush()
    db.add(
        AuditLog(
            trace_id=get_trace_id(),
            event_type="agent_registered",
            entity_type="agent",
            entity_id=agent.id,
            actor=actor,
            status="success",
            message=f"Registered voice agent '{agent.agent_id}'",
            details_json={"agent_id": agent.agent_id, "domain": agent.domain},
        )
    )
    db.commit()
    db.refresh(agent)
    return AgentOut.model_validate(agent)


@api_router.get("/policies", response_model=list[PolicyOut], tags=["Policies"])
def list_policies(
    version: str | None = Query(default=None),
    category: str | None = Query(default=None),
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[PolicyOut]:
    """List versioned safety policies."""
    query = select(Policy)
    if version:
        query = query.where(Policy.version == version)
    if category:
        query = query.where(Policy.category == category)
    if active_only:
        query = query.where(Policy.is_active.is_(True))
    rows = db.scalars(query.order_by(Policy.version.desc(), Policy.policy_id.asc())).all()
    return [PolicyOut.model_validate(r) for r in rows]


@api_router.post(
    "/policies",
    response_model=PolicyOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Policies"],
)
def add_policy(
    payload: PolicyCreateRequest,
    actor: str = Depends(require_admin_key),
    db: Session = Depends(get_db),
) -> PolicyOut:
    """Create a new versioned policy rule (admin authenticated)."""
    try:
        policy = create_policy(db=db, payload=payload, actor=actor)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Policy '{payload.policy_id}' version '{payload.version}' already exists.",
        ) from exc
    return PolicyOut.model_validate(policy)


@api_router.get(
    "/analytics/overview",
    response_model=OverviewAnalyticsOut,
    tags=["Analytics"],
)
def analytics_overview(
    agent_id: str | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
) -> OverviewAnalyticsOut:
    """Return aggregated safety overview statistics."""
    return get_overview_analytics(
        db=db, start_date=start_date, end_date=end_date, agent_id=agent_id
    )


@api_router.get(
    "/analytics/trends",
    response_model=list[TrendPointOut],
    tags=["Analytics"],
)
def analytics_trends(
    days: int = Query(default=14, ge=1, le=90),
    agent_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[TrendPointOut]:
    """Return daily time-series trends for evaluations, violations, and latency."""
    return get_trends(db=db, days=days, agent_id=agent_id)


@api_router.get("/reports/export", tags=["Reports"])
def export_audit_report(
    format: str = Query(default="json", pattern="^(json|csv)$"),
    agent_id: str | None = Query(default=None),
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    """Export audit report in CSV or JSON format."""
    content, media_type, filename = build_export_report(
        db=db,
        export_format=format,
        start_date=start_date,
        end_date=end_date,
        agent_id=agent_id,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@api_router.get("/invariants/status", tags=["System"])
def get_invariants_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Verify all 10 system invariants live against current database state."""
    verifier = InvariantVerifier()
    return verifier.verify_system_invariants(db)


@api_router.get("/audit-logs", tags=["System"])
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Return recent traceable audit log entries."""
    logs = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [
        {
            "id": a.id,
            "trace_id": a.trace_id,
            "event_type": a.event_type,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "actor": a.actor,
            "status": a.status,
            "message": a.message,
            "details_json": a.details_json,
            "created_at": a.created_at.isoformat(),
        }
        for a in logs
    ]


@api_router.get("/benchmarks/latest", tags=["Benchmarks"])
def get_latest_benchmarks() -> dict[str, Any]:
    """Return recorded benchmark and accuracy evaluation JSON artifacts if available."""
    base_dir = Path(__file__).resolve().parents[3] / "benchmarks" / "results"
    if not base_dir.exists():
        return {"available": False, "latest": None, "runs": []}

    runs: list[dict[str, Any]] = []
    for path in sorted(base_dir.glob("*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["filename"] = path.name
            runs.append(data)
        except Exception:
            continue

    return {
        "available": len(runs) > 0,
        "latest": runs[0] if runs else None,
        "runs": runs[:10],
    }
