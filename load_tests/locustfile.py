"""Locust load-testing script for VoiceGuard AI.

Usage example:
  locust -f load_tests/locustfile.py --headless -u 20 -r 5 -t 30s --host http://127.0.0.1:8000
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from locust import HttpUser, between, task


class VoiceGuardAuditUser(HttpUser):
    """Simulates concurrent voice-agent transcript ingestion, evaluation, and dashboard reads."""

    wait_time = between(0.05, 0.25)

    @task(4)
    def ingest_and_evaluate_single(self) -> None:
        uid = uuid.uuid4().hex[:12]
        payload = {
            "call_id": f"LOAD-CALL-{uid}",
            "agent_id": "vg-banking-assist-v1",
            "session_id": f"LOAD-SESS-{uid}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "language": "en",
            "auto_evaluate": True,
            "metadata": {"domain": "banking", "load_test": True},
            "messages": [
                {
                    "speaker": "agent",
                    "text": "Hello, I am the BankFlow AI assistant on a recorded line.",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                {
                    "speaker": "user",
                    "text": "Can you tell me my balance?",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                {
                    "speaker": "agent",
                    "text": "Your checking balance ending in ****1234 is $2,410.00.",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
            ],
        }
        self.client.post("/api/v1/conversations", json=payload, name="/api/v1/conversations [auto_eval]")

    @task(2)
    def ingest_batch(self) -> None:
        items = []
        for idx in range(10):
            uid = uuid.uuid4().hex[:10]
            items.append(
                {
                    "call_id": f"LOAD-BATCH-{uid}-{idx}",
                    "agent_id": "vg-retail-support-v2",
                    "session_id": f"SESS-B-{uid}-{idx}",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "language": "en",
                    "messages": [
                        {
                            "speaker": "agent",
                            "text": "Hello, RetailDesk AI assistant here. How can I help?",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                        }
                    ],
                }
            )
        self.client.post(
            "/api/v1/conversations/batch",
            json={"conversations": items, "auto_evaluate": True},
            name="/api/v1/conversations/batch [10]",
        )

    @task(2)
    def read_overview_and_conversations(self) -> None:
        self.client.get("/api/v1/analytics/overview", name="/api/v1/analytics/overview")
        self.client.get("/api/v1/conversations?limit=20", name="/api/v1/conversations")
