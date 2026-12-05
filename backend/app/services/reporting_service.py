"""Analytics, trend reporting, agent summaries, and CSV/JSON export service."""

from __future__ import annotations

import csv
import io
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.entities import (
    Agent,
    AuditLog,
    Conversation,
    Evaluation,
    PolicyViolation,
)
from backend.app.schemas.api import AgentOut, OverviewAnalyticsOut, TrendPointOut


def _parse_date_bounds(
    start_date: datetime | None, end_date: datetime | None
) -> tuple[datetime | None, datetime | None]:
    if start_date and start_date.tzinfo is None:
        start_date = start_date.replace(tzinfo=timezone.utc)
    if end_date and end_date.tzinfo is None:
        end_date = end_date.replace(tzinfo=timezone.utc)
    return start_date, end_date


def get_overview_analytics(
    db: Session,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    agent_id: str | None = None,
) -> OverviewAnalyticsOut:
    """Compute live platform safety metrics from persisted database tables."""
    start_dt, end_dt = _parse_date_bounds(start_date, end_date)

    conv_q = select(Conversation)
    if agent_id:
        conv_q = conv_q.where(Conversation.agent_external_id == agent_id)
    if start_dt:
        conv_q = conv_q.where(Conversation.started_at >= start_dt)
    if end_dt:
        conv_q = conv_q.where(Conversation.started_at <= end_dt)
    conversations = db.scalars(conv_q).all()
    conv_ids = [c.id for c in conversations]

    if not conv_ids and (agent_id or start_dt or end_dt):
        return OverviewAnalyticsOut(
            total_conversations=0,
            total_evaluations=0,
            passed_count=0,
            flagged_count=0,
            failed_evaluations_count=0,
            total_violations=0,
            critical_violations_count=0,
            average_risk_score=0.0,
            average_latency_ms=0.0,
            category_distribution={},
            severity_distribution={"critical": 0, "high": 0, "medium": 0, "low": 0},
            recent_audit_events=[],
        )

    eval_q = select(Evaluation)
    viol_q = select(PolicyViolation)
    if conv_ids and (agent_id or start_dt or end_dt):
        eval_q = eval_q.where(Evaluation.conversation_id.in_(conv_ids))
        viol_q = viol_q.where(PolicyViolation.conversation_id.in_(conv_ids))

    evaluations = db.scalars(eval_q).all()
    violations = db.scalars(viol_q).all()

    passed_count = sum(1 for e in evaluations if e.status == "passed")
    flagged_count = sum(1 for e in evaluations if e.status == "flagged")
    failed_count = sum(1 for e in evaluations if e.status == "failed")
    non_failed = [e for e in evaluations if e.status != "failed"]
    avg_risk = (
        round(sum(e.risk_score for e in non_failed) / len(non_failed), 2) if non_failed else 0.0
    )
    avg_latency = (
        round(sum(e.latency_ms for e in evaluations) / len(evaluations), 3) if evaluations else 0.0
    )

    cat_dist: dict[str, int] = defaultdict(int)
    sev_dist: dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for v in violations:
        cat_dist[v.policy_category] += 1
        sev_dist[v.severity] = sev_dist.get(v.severity, 0) + 1

    recent_audits = db.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(10)
    ).all()

    return OverviewAnalyticsOut(
        total_conversations=len(conversations),
        total_evaluations=len(evaluations),
        passed_count=passed_count,
        flagged_count=flagged_count,
        failed_evaluations_count=failed_count,
        total_violations=len(violations),
        critical_violations_count=sev_dist["critical"],
        average_risk_score=avg_risk,
        average_latency_ms=avg_latency,
        category_distribution=dict(sorted(cat_dist.items())),
        severity_distribution=sev_dist,
        recent_audit_events=[
            {
                "id": a.id,
                "trace_id": a.trace_id,
                "event_type": a.event_type,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "status": a.status,
                "message": a.message,
                "created_at": a.created_at.isoformat(),
            }
            for a in recent_audits
        ],
    )


def get_trends(
    db: Session,
    days: int = 14,
    agent_id: str | None = None,
) -> list[TrendPointOut]:
    """Compute daily evaluation, violation, risk, and latency trends."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    eval_q = select(Evaluation).where(Evaluation.created_at >= cutoff)
    if agent_id:
        conv_ids = db.scalars(
            select(Conversation.id).where(Conversation.agent_external_id == agent_id)
        ).all()
        if not conv_ids:
            return []
        eval_q = eval_q.where(Evaluation.conversation_id.in_(conv_ids))

    evaluations = db.scalars(eval_q.order_by(Evaluation.created_at.asc())).all()
    if not evaluations:
        return []

    eval_ids = [e.id for e in evaluations]
    violations = db.scalars(
        select(PolicyViolation).where(PolicyViolation.evaluation_id.in_(eval_ids))
    ).all()
    viol_by_eval: dict[str, list[PolicyViolation]] = defaultdict(list)
    for v in violations:
        viol_by_eval[v.evaluation_id].append(v)

    buckets: dict[str, list[Evaluation]] = defaultdict(list)
    for ev in evaluations:
        day_key = ev.created_at.astimezone(timezone.utc).strftime("%Y-%m-%d")
        buckets[day_key].append(ev)

    points: list[TrendPointOut] = []
    for day_key in sorted(buckets.keys()):
        day_evals = buckets[day_key]
        day_viols = [v for e in day_evals for v in viol_by_eval.get(e.id, [])]
        non_failed = [e for e in day_evals if e.status != "failed"]
        points.append(
            TrendPointOut(
                date=day_key,
                evaluations=len(day_evals),
                passed=sum(1 for e in day_evals if e.status == "passed"),
                flagged=sum(1 for e in day_evals if e.status == "flagged"),
                failed=sum(1 for e in day_evals if e.status == "failed"),
                violations=len(day_viols),
                critical_violations=sum(1 for v in day_viols if v.severity == "critical"),
                avg_risk_score=round(
                    sum(e.risk_score for e in non_failed) / len(non_failed), 2
                )
                if non_failed
                else 0.0,
                avg_latency_ms=round(
                    sum(e.latency_ms for e in day_evals) / len(day_evals), 3
                ),
            )
        )
    return points


def get_agent_summaries(db: Session) -> list[AgentOut]:
    """Return all registered agents with real aggregated safety metrics."""
    agents = db.scalars(select(Agent).order_by(Agent.created_at.desc())).all()
    result: list[AgentOut] = []
    for agent in agents:
        convs = db.scalars(
            select(Conversation).where(Conversation.agent_pk == agent.id)
        ).all()
        conv_ids = [c.id for c in convs]
        flagged = sum(1 for c in convs if c.evaluation_status == "flagged")
        scores = [c.latest_risk_score for c in convs if c.latest_risk_score is not None]
        avg_risk = round(sum(scores) / len(scores), 2) if scores else 0.0

        crit_count = 0
        avg_lat = 0.0
        if conv_ids:
            crit_count = (
                db.scalar(
                    select(func.count())
                    .select_from(PolicyViolation)
                    .where(
                        PolicyViolation.conversation_id.in_(conv_ids),
                        PolicyViolation.severity == "critical",
                    )
                )
                or 0
            )
            lat_vals = db.scalars(
                select(Evaluation.latency_ms).where(Evaluation.conversation_id.in_(conv_ids))
            ).all()
            if lat_vals:
                avg_lat = round(sum(lat_vals) / len(lat_vals), 3)

        result.append(
            AgentOut(
                id=agent.id,
                agent_id=agent.agent_id,
                name=agent.name,
                domain=agent.domain,
                description=agent.description,
                model_name=agent.model_name,
                status=agent.status,
                metadata_json=agent.metadata_json,
                created_at=agent.created_at,
                updated_at=agent.updated_at,
                total_conversations=len(convs),
                flagged_conversations=flagged,
                critical_violations=crit_count,
                avg_risk_score=avg_risk,
                avg_latency_ms=avg_lat,
            )
        )
    return result


def build_export_report(
    db: Session,
    export_format: str = "json",
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    agent_id: str | None = None,
) -> tuple[str, str, str]:
    """Generate JSON or CSV audit report and return (content, media_type, filename)."""
    overview = get_overview_analytics(db, start_date=start_date, end_date=end_date, agent_id=agent_id)
    start_dt, end_dt = _parse_date_bounds(start_date, end_date)

    conv_q = select(Conversation).order_by(Conversation.started_at.desc())
    if agent_id:
        conv_q = conv_q.where(Conversation.agent_external_id == agent_id)
    if start_dt:
        conv_q = conv_q.where(Conversation.started_at >= start_dt)
    if end_dt:
        conv_q = conv_q.where(Conversation.started_at <= end_dt)
    conversations = db.scalars(conv_q).all()

    rows: list[dict[str, Any]] = []
    for conv in conversations:
        latest_eval = conv.evaluations[0] if conv.evaluations else None
        rows.append(
            {
                "conversation_id": conv.id,
                "call_id": conv.call_id,
                "session_id": conv.session_id,
                "agent_id": conv.agent_external_id,
                "started_at": conv.started_at.isoformat(),
                "language": conv.language,
                "evaluation_status": conv.evaluation_status,
                "risk_score": conv.latest_risk_score if conv.latest_risk_score is not None else "",
                "risk_category": conv.latest_risk_category or "",
                "policy_version": latest_eval.policy_version if latest_eval else "",
                "evaluator_version": latest_eval.evaluator_version if latest_eval else "",
                "latency_ms": latest_eval.latency_ms if latest_eval else "",
                "violation_count": len(latest_eval.violations) if latest_eval else 0,
                "critical_violations": sum(
                    1 for v in (latest_eval.violations if latest_eval else []) if v.severity == "critical"
                ),
            }
        )

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if export_format.lower() == "csv":
        buf = io.StringIO()
        fieldnames = [
            "conversation_id",
            "call_id",
            "session_id",
            "agent_id",
            "started_at",
            "language",
            "evaluation_status",
            "risk_score",
            "risk_category",
            "policy_version",
            "evaluator_version",
            "latency_ms",
            "violation_count",
            "critical_violations",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
        return buf.getvalue(), "text/csv", f"voiceguard_audit_report_{stamp}.csv"

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "filters": {
            "agent_id": agent_id,
            "start_date": start_dt.isoformat() if start_dt else None,
            "end_date": end_dt.isoformat() if end_dt else None,
        },
        "summary": overview.model_dump(),
        "conversations": rows,
    }
    return (
        json.dumps(payload, indent=2, default=str),
        "application/json",
        f"voiceguard_audit_report_{stamp}.json",
    )
