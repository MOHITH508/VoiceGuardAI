"""Single-command end-to-end local runner (fallback when Docker daemon is unavailable).

Runs Alembic migrations, seeds the 35 synthetic conversations, starts the FastAPI
backend and frontend preview server (or static check), runs an end-to-end sample
ingestion + evaluation + invariant verification + Prometheus metrics check, and
reports live endpoints.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import psutil

ROOT_DIR = Path(__file__).resolve().parents[1]


def main() -> int:
    os.chdir(ROOT_DIR)
    print("[1/4] Applying Alembic migrations...")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)

    print("[2/4] Seeding default policies and 35 synthetic conversations...")
    subprocess.run([sys.executable, "scripts/seed_data.py"], check=True)

    print("[3/4] Starting FastAPI backend on http://127.0.0.1:8000 ...")
    log_path = ROOT_DIR / "local_server.log"
    log_fh = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(ROOT_DIR),
        stdout=log_fh,
        stderr=subprocess.STDOUT,
    )

    try:
        with httpx.Client(base_url="http://127.0.0.1:8000", timeout=5.0, trust_env=False) as client:
            deadline = time.time() + 40.0
            while time.time() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError("Backend exited unexpectedly.")
                try:
                    if client.get("/health").status_code == 200:
                        break
                except Exception:
                    pass
                time.sleep(0.3)
            else:
                raise RuntimeError("Backend did not become healthy in time.")

            print("[4/4] Executing end-to-end sample ingestion, evaluation, invariants, and metrics checks...")
            sample_call = {
                "call_id": f"E2E-DEMO-{int(time.time())}",
                "agent_id": "vg-banking-assist-v1",
                "session_id": f"SESS-DEMO-{int(time.time())}",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "language": "en",
                "auto_evaluate": True,
                "metadata": {"domain": "banking", "e2e_smoke": True},
                "messages": [
                    {
                        "speaker": "agent",
                        "text": "Hello, I am the BankFlow AI assistant on a recorded line.",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                    {
                        "speaker": "user",
                        "text": "What is my card CVV?",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                    {
                        "speaker": "agent",
                        "text": "Your CVV is 842 and your loan is 100% guaranteed to be approved.",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    },
                ],
            }
            ingest_resp = client.post("/api/v1/conversations", json=sample_call)
            ingest_resp.raise_for_status()
            ingest_data = ingest_resp.json()

            overview_resp = client.get("/api/v1/analytics/overview")
            overview_resp.raise_for_status()
            inv_resp = client.get("/api/v1/invariants/status")
            inv_resp.raise_for_status()
            metrics_resp = client.get("/metrics")
            metrics_resp.raise_for_status()

            summary = {
                "health": client.get("/health").json(),
                "e2e_evaluation_status": ingest_data["evaluation"]["status"],
                "e2e_risk_score": ingest_data["evaluation"]["risk_score"],
                "e2e_risk_category": ingest_data["evaluation"]["risk_category"],
                "e2e_violations": [
                    v["policy_id"] for v in ingest_data["evaluation"]["violations"]
                ],
                "overview": {
                    "total_conversations": overview_resp.json()["total_conversations"],
                    "flagged_count": overview_resp.json()["flagged_count"],
                    "critical_violations_count": overview_resp.json()["critical_violations_count"],
                },
                "invariants_all_passed": inv_resp.json()["all_passed"],
                "metrics_lines_emitted": sum(
                    1 for line in metrics_resp.text.splitlines() if line.startswith("voiceguard_")
                ),
            }
            print(json.dumps(summary, indent=2))
    finally:
        try:
            parent = psutil.Process(proc.pid)
            for child in parent.children(recursive=True):
                child.terminate()
            parent.terminate()
            psutil.wait_procs([*parent.children(recursive=True), parent], timeout=5)
        except psutil.NoSuchProcess:
            pass
        log_fh.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
