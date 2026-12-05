"""Prometheus metrics instrumentation for VoiceGuard AI."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

INGESTIONS_TOTAL = Counter(
    "voiceguard_ingestions_total",
    "Total number of conversation ingestion requests",
    ["outcome"],  # created | replay | failed
)

EVALUATIONS_TOTAL = Counter(
    "voiceguard_evaluations_total",
    "Total number of completed safety evaluations",
    ["status"],  # passed | flagged | failed
)

EVALUATION_FAILURES_TOTAL = Counter(
    "voiceguard_evaluation_failures_total",
    "Total number of failed safety evaluations",
    ["reason"],
)

VIOLATIONS_TOTAL = Counter(
    "voiceguard_violations_total",
    "Total number of policy violations detected",
    ["category", "severity", "finding_type"],
)

CRITICAL_VIOLATIONS_TOTAL = Counter(
    "voiceguard_critical_violations_total",
    "Total number of critical policy violations detected",
    ["category"],
)

EVALUATION_LATENCY_SECONDS = Histogram(
    "voiceguard_evaluation_latency_seconds",
    "Latency of safety evaluation pipeline in seconds",
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

ACTIVE_EVALUATIONS = Gauge(
    "voiceguard_active_evaluations",
    "Number of evaluations currently in progress",
)
