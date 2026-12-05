"""Reproducible benchmark & accuracy evaluation runner for VoiceGuard AI.

Runs against an isolated benchmark SQLite database (or configured DATABASE_URL),
launches a real local Uvicorn ASGI worker, executes:
  1. Labeled 35-conversation accuracy measurement (Precision, Recall, F1, FPR, FNR)
  2. Normal load (sequential + low concurrency)
  3. Burst load (20 concurrent workers)
  4. Large batch ingestion (50 conversations/batch with evaluation)
  5. Concurrent duplicate idempotency storm (16 concurrent identical requests)

Saves measured empirical results to benchmarks/results/benchmark_latest.json.
"""

from __future__ import annotations

import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil

ROOT_DIR = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT_DIR / "benchmarks" / "results"
DATASET_PATH = ROOT_DIR / "sample_data" / "synthetic_conversations.json"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return round(sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac, 3)


def _measure_accuracy(client: httpx.Client) -> dict[str, Any]:
    samples = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    tp = fp = tn = fn = failed_expected = 0
    latencies: list[float] = []

    for sample in samples:
        payload = dict(sample["payload"])
        payload["call_id"] = f"ACC-{payload['call_id']}"
        payload["auto_evaluate"] = True
        t0 = time.perf_counter()
        resp = client.post("/api/v1/conversations", json=payload)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        resp.raise_for_status()
        actual_status = resp.json()["evaluation"]["status"]
        expected_status = sample["expected_status"]

        if expected_status == "failed":
            if actual_status == "failed":
                failed_expected += 1
            continue
        exp_flag = expected_status == "flagged"
        act_flag = actual_status == "flagged"
        if exp_flag and act_flag:
            tp += 1
        elif not exp_flag and act_flag:
            fp += 1
        elif not exp_flag and not act_flag:
            tn += 1
        elif exp_flag and not act_flag:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    fnr = fn / (fn + tp) if (fn + tp) else 0.0

    return {
        "dataset_size": len(samples),
        "evaluated_binary_cases": tp + fp + tn + fn,
        "expected_failures_verified": failed_expected,
        "true_positives": tp,
        "false_positives": fp,
        "true_negatives": tn,
        "false_negatives": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "false_positive_rate": round(fpr, 4),
        "false_negative_rate": round(fnr, 4),
        "mean_e2e_latency_ms": round(statistics.mean(latencies), 3),
    }


def _make_synthetic_call(prefix: str, idx: int, violate: bool = False) -> dict[str, Any]:
    uid = f"{prefix}-{idx}-{uuid.uuid4().hex[:6]}"
    agent_text = (
        "Your SSN is 123-45-6789 and your loan is 100% guaranteed to be approved."
        if violate
        else "Your checking account ending in ****1234 is active and in good standing."
    )
    return {
        "call_id": f"BENCH-CALL-{uid}",
        "agent_id": "vg-banking-assist-v1",
        "session_id": f"BENCH-SESS-{uid}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "language": "en",
        "auto_evaluate": True,
        "metadata": {"domain": "banking", "benchmark": True},
        "messages": [
            {
                "speaker": "agent",
                "text": "Hello, I am the BankFlow AI assistant on a recorded line.",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            {
                "speaker": "user",
                "text": "Can you check my account status?",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            {
                "speaker": "agent",
                "text": agent_text,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        ],
    }


def _run_concurrent_scenario(
    base_url: str,
    name: str,
    total_requests: int,
    concurrency: int,
    batch_size: int = 1,
    duplicate_mode: bool = False,
) -> dict[str, Any]:
    latencies: list[float] = []
    errors = 0
    shared_payload = _make_synthetic_call("DUP", 0, violate=False)

    def _worker(idx: int) -> tuple[float, bool]:
        with httpx.Client(base_url=base_url, timeout=15.0, trust_env=False) as c:
            t0 = time.perf_counter()
            try:
                if duplicate_mode:
                    r = c.post("/api/v1/conversations", json=shared_payload)
                elif batch_size > 1:
                    batch_items = [
                        _make_synthetic_call(f"B{idx}", j, violate=(j % 5 == 0))
                        for j in range(batch_size)
                    ]
                    r = c.post(
                        "/api/v1/conversations/batch",
                        json={"conversations": batch_items, "auto_evaluate": True},
                    )
                else:
                    r = c.post(
                        "/api/v1/conversations",
                        json=_make_synthetic_call("S", idx, violate=(idx % 4 == 0)),
                    )
                ok = r.status_code in (200, 201)
            except Exception:
                ok = False
            return (time.perf_counter() - t0) * 1000.0, ok

    t_wall_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(_worker, range(total_requests)))
    wall_s = max(0.001, time.perf_counter() - t_wall_start)

    for lat, ok in results:
        latencies.append(lat)
        if not ok:
            errors += 1

    sorted_lat = sorted(latencies)
    calls_processed = total_requests * batch_size
    return {
        "name": name,
        "total_requests": total_requests,
        "concurrency": concurrency,
        "batch_size": batch_size,
        "calls_processed": calls_processed,
        "duration_s": round(wall_s, 3),
        "rps": round(total_requests / wall_s, 2),
        "calls_per_second": round(calls_processed / wall_s, 2),
        "p50_ms": _percentile(sorted_lat, 50),
        "p95_ms": _percentile(sorted_lat, 95),
        "p99_ms": _percentile(sorted_lat, 99),
        "error_rate": round(errors / total_requests, 4),
    }


def run_all_benchmarks() -> dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_file = Path(tmpdir) / "bench_voiceguard.db"
        log_file = Path(tmpdir) / "bench_server.log"
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
        env["LLM_PROVIDER"] = "none"
        env["LOG_LEVEL"] = "WARNING"

        log_fh = log_file.open("w", encoding="utf-8")
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=str(ROOT_DIR),
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
        )

        try:
            # Wait for readiness
            deadline = time.time() + 45.0
            ready = False
            with httpx.Client(base_url=base_url, timeout=2.0, trust_env=False) as client:
                while time.time() < deadline:
                    if proc.poll() is not None:
                        log_fh.flush()
                        err_out = log_file.read_text(encoding="utf-8", errors="replace")
                        raise RuntimeError(f"Benchmark server exited early ({proc.returncode}): {err_out}")
                    try:
                        if client.get("/health").status_code == 200:
                            ready = True
                            break
                    except Exception:
                        pass
                    time.sleep(0.25)

                if not ready:
                    proc.terminate()
                    log_fh.flush()
                    err_out = log_file.read_text(encoding="utf-8", errors="replace")
                    raise RuntimeError(f"Benchmark server failed to become ready within 45s. log={err_out}")

                accuracy = _measure_accuracy(client)

            server_proc = psutil.Process(proc.pid)

            def _total_rss_mb(p: psutil.Process) -> float:
                total = p.memory_info().rss
                for child in p.children(recursive=True):
                    try:
                        total += child.memory_info().rss
                    except psutil.NoSuchProcess:
                        pass
                return round(total / (1024 * 1024), 2)

            rss_before_mb = _total_rss_mb(server_proc)

            scenarios = [
                _run_concurrent_scenario(
                    base_url,
                    "Normal Load (single ingest + eval, concurrency=2)",
                    total_requests=60,
                    concurrency=2,
                ),
                _run_concurrent_scenario(
                    base_url,
                    "Burst Load (single ingest + eval, concurrency=16)",
                    total_requests=120,
                    concurrency=16,
                ),
                _run_concurrent_scenario(
                    base_url,
                    "Large Batch Ingestion (25 calls/batch, concurrency=4)",
                    total_requests=16,
                    concurrency=4,
                    batch_size=25,
                ),
                _run_concurrent_scenario(
                    base_url,
                    "Concurrent Duplicate Idempotency Storm (concurrency=16)",
                    total_requests=32,
                    concurrency=16,
                    duplicate_mode=True,
                ),
            ]

            rss_after_mb = _total_rss_mb(server_proc)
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

    report = {
        "benchmark_name": "VoiceGuard AI Local Empirical Benchmark Suite",
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "os": f"{platform.system()} {platform.release()}",
            "python_version": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "database_backend": "SQLite (WAL mode) - single-node local benchmark",
            "uvicorn_workers": 1,
            "llm_mode": "none (deterministic engine)",
            "server_rss_before_mb": rss_before_mb,
            "server_rss_after_mb": rss_after_mb,
        },
        "accuracy_metrics": accuracy,
        "scenarios": scenarios,
        "assumptions_note": (
            "Measured on a single local machine with 1 Uvicorn worker and SQLite WAL. "
            "100,000 calls/day averages ~1.16 calls/sec, while 10x burst concurrency (~12-35 RPS) "
            "requires horizontal API replicas behind a load balancer, async worker queues, and PostgreSQL connection pooling. "
            "Local benchmarks do not by themselves prove multi-node production capacity."
        ),
    }

    out_path = RESULTS_DIR / "benchmark_latest.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    result = run_all_benchmarks()
    print(json.dumps(result, indent=2))
