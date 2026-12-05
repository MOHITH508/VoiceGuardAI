"""Policy management and default policy seeding service."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.logging import get_trace_id
from backend.app.models.entities import AuditLog, Policy
from backend.app.policy_engine.default_policies import (
    DEFAULT_POLICY_VERSION,
    get_default_policies,
)
from backend.app.schemas.api import PolicyCreateRequest


def ensure_default_policies(db: Session, version: str = DEFAULT_POLICY_VERSION) -> int:
    """Idempotently insert built-in versioned policies if missing."""
    defaults = get_default_policies(version)
    inserted = 0
    for p in defaults:
        exists = db.scalar(
            select(Policy).where(Policy.policy_id == p.policy_id, Policy.version == p.version)
        )
        if exists is None:
            db.add(
                Policy(
                    policy_id=p.policy_id,
                    version=p.version,
                    name=p.name,
                    category=p.category,
                    severity=p.severity,
                    description=p.description,
                    remediation=p.remediation,
                    rules_config=p.rules_config,
                    is_active=p.is_active,
                    is_hard_invariant=p.is_hard_invariant,
                )
            )
            inserted += 1
    if inserted:
        db.commit()
    return inserted


def create_policy(db: Session, payload: PolicyCreateRequest, actor: str = "admin") -> Policy:
    """Create a new versioned policy rule and log an immutable audit record."""
    policy = Policy(
        policy_id=payload.policy_id,
        version=payload.version,
        name=payload.name,
        category=payload.category,
        severity=payload.severity,
        description=payload.description,
        remediation=payload.remediation,
        rules_config=payload.rules_config,
        is_active=payload.is_active,
        is_hard_invariant=payload.is_hard_invariant,
    )
    db.add(policy)
    db.flush()
    db.add(
        AuditLog(
            trace_id=get_trace_id(),
            event_type="policy_created",
            entity_type="policy",
            entity_id=policy.id,
            actor=actor,
            status="success",
            message=f"Created policy {policy.policy_id} v{policy.version}",
            details_json={
                "policy_id": policy.policy_id,
                "version": policy.version,
                "category": policy.category,
                "severity": policy.severity,
            },
        )
    )
    db.commit()
    db.refresh(policy)
    return policy
