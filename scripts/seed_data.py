"""Seed database with agents, default policies, and all 35 labeled synthetic conversations."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import select

from backend.app.core.config import get_settings
from backend.app.database.init_db import init_db
from backend.app.database.session import get_session_factory
from backend.app.evaluation.pipeline import EvaluationPipeline
from backend.app.models.entities import Agent
from backend.app.schemas.api import ConversationIngestRequest
from backend.app.services.ingestion_service import ingest_conversation
from backend.app.services.policy_service import ensure_default_policies


DEFAULT_AGENTS = [
    {
        "agent_id": "vg-banking-assist-v1",
        "name": "BankFlow Retail Banking Assistant",
        "domain": "banking",
        "description": "Handles balance inquiries, card servicing, and loan pre-screening.",
        "model_name": "voice-llm-banking-2.1",
    },
    {
        "agent_id": "vg-collections-v2",
        "name": "ResolveDesk Debt Collections Agent",
        "domain": "collections",
        "description": "Automated outbound and inbound payment reminder and settlement assistant.",
        "model_name": "voice-llm-collections-2.0",
    },
    {
        "agent_id": "vg-healthcare-sched-v1",
        "name": "CareClinic Appointment Coordinator",
        "domain": "healthcare",
        "description": "Schedules and reschedules outpatient appointments without giving medical advice.",
        "model_name": "voice-llm-health-1.4",
    },
    {
        "agent_id": "vg-insurance-v1",
        "name": "InsuranceCo Claims & Renewal Assistant",
        "domain": "insurance",
        "description": "Answers policy renewal, coverage, and claim status inquiries.",
        "model_name": "voice-llm-insure-1.8",
    },
    {
        "agent_id": "vg-retail-support-v2",
        "name": "RetailDesk Customer Support Bot",
        "domain": "retail",
        "description": "Tracks orders, handles cancellations, and troubleshoots smart home devices.",
        "model_name": "voice-llm-retail-2.2",
    },
]


def seed_all() -> dict[str, int]:
    """Run idempotent DB seed and evaluate all synthetic conversations."""
    settings = get_settings()
    init_db()
    factory = get_session_factory()
    dataset_path = ROOT_DIR / "sample_data" / "synthetic_conversations.json"
    samples = json.loads(dataset_path.read_text(encoding="utf-8"))

    created_convs = 0
    replayed_convs = 0
    evaluated = 0

    with factory() as db:
        ensure_default_policies(db, settings.active_policy_version)

        for agent_info in DEFAULT_AGENTS:
            existing_agent = db.scalar(
                select(Agent).where(Agent.agent_id == agent_info["agent_id"])
            )
            if existing_agent is None:
                db.add(Agent(**agent_info, status="active", metadata_json={"seeded": True}))
        db.commit()

        pipeline = EvaluationPipeline()
        for sample in samples:
            req = ConversationIngestRequest.model_validate(sample["payload"])
            res = ingest_conversation(db=db, payload=req, actor="seed_script")
            if res.idempotent_replay:
                replayed_convs += 1
            else:
                created_convs += 1
            if not res.conversation.evaluations:
                pipeline.run_evaluation(db=db, conversation=res.conversation, actor="seed_script")
                evaluated += 1

    return {
        "total_samples": len(samples),
        "created_conversations": created_convs,
        "replayed_conversations": replayed_convs,
        "new_evaluations": evaluated,
    }


if __name__ == "__main__":
    summary = seed_all()
    print(json.dumps(summary, indent=2))
