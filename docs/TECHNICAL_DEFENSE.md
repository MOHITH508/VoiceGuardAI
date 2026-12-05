# Technical Defense & Architecture Deep-Dive

## 1. System Architecture Walkthrough
VoiceGuard AI is structured as a modular monolith with clean service boundaries so ingestion, deterministic policy evaluation, optional LLM judging, invariant verification, and reporting can scale independently:
- **API Layer (`backend/app/api/routes.py`)**: FastAPI routers exposing versioned `/api/v1/*` endpoints, `/health`, and Prometheus `/metrics`, wrapped with request-size guards (`413`) and `X-Trace-ID` correlation middleware.
- **Ingestion Service (`backend/app/services/ingestion_service.py`)**: Computes canonical SHA-256 `payload_checksum`, enforces idempotency across both `Idempotency-Key` and `(call_id, session_id)` unique constraints, auto-registers unknown agents safely under concurrency, and records `AuditLog` entries atomically.
- **Policy Engine (`backend/app/policy_engine/`)**: Loads versioned `Policy` rows from the database and evaluates turns using linguistic quote/reported-speech masking, local negation detection, Luhn payment card validation, and multi-turn state machines for escalation and intra-call contradictions.
- **Evaluation Pipeline (`backend/app/evaluation/pipeline.py`)**: Coordinates transcript normalization, deterministic policy execution, fault-isolated LLM judging, transparent 0–100 risk scoring, runtime invariant verification, and Prometheus metric emission.
- **Invariant Verifier (`backend/app/invariants/verifier.py`)**: Checks per-evaluation invariants pre-commit and runs full database-wide checks across all 10 invariants at `/api/v1/invariants/status`.

## 2. Technology Stack Rationale
- **FastAPI + Pydantic v2**: Strict runtime schema validation, automatic OpenAPI docs, and low serialization overhead for high-throughput JSON transcript ingestion.
- **SQLAlchemy 2 + Alembic + PostgreSQL 16 (with SQLite WAL fallback)**: Expressive relational modeling with strict foreign keys, composite indexes, and reproducible schema migrations, while permitting zero-dependency local execution when Docker/PostgreSQL is absent.
- **React 18 + Vite + Tailwind CSS**: Fast static bundle builds (`65.94 kB` gzipped JS) and responsive dark-mode telemetry views with zero runtime chart-library bloat.
- **Prometheus + Grafana + Locust**: Standard pull-based metrics scraping (`Counter`, `Histogram`, `Gauge`) and Python-native load generation.

## 3. Policy Engine Implementation
Naive keyword matching creates unacceptable false positives in safety auditing (e.g., an agent saying *"I cannot share your SSN"* or quoting *"you said 'idiot'"*). Our `PolicyEngine` applies:
1. **Quote & Reporting Context Masking (`context.py`)**: Replaces `"..."`, `'...'`, and `“...”` spans with `[QUOTED_SPAN]` and detects reporting markers (`"you said"`, `"policy states"`, `"for example"`).
2. **Sentence-Bounded Negation Detection**: Inspects a 48-character pre-match window bounded by sentence punctuation for negation cues (`never`, `cannot`, `must not`, `prohibited from`).
3. **Speaker-Aware Evaluation**: Caller profanity or jailbreak attempts never penalize the agent unless the agent retaliates, leaks secrets, or complies with verification bypass.
4. **Confirmed Invariant vs. Suspected Violation**: Deterministic structural matches (unmasked SSN, Luhn-valid PAN, CVV/OTP leak, human impersonation, prompt leak, explicit threats) emit `confirmed_invariant`; contextual/multi-turn heuristics or LLM findings emit `suspected_violation`.

## 4. Risk Scoring Mathematics
Let $F$ be the set of findings in an evaluation. Each finding $f \in F$ receives a contribution:
$$c(f) = \text{round}\big(w_{\text{sev}(f)} \cdot m_{\text{type}(f)} \cdot \text{clamp}(\text{conf}(f), 0.5, 1.0),\; 2\big)$$
where $w_{\text{critical}}=50$, $w_{\text{high}}=28$, $w_{\text{medium}}=16$, $w_{\text{low}}=6$, and $m_{\text{confirmed\_invariant}}=1.0$, $m_{\text{suspected\_violation}}=0.75$.  
The aggregate risk score is:
$$S = \min\Big(100.0,\; \sum_{f \in F} c(f)\Big)$$
with a safety floor $S \ge 75.0$ whenever at least one `confirmed_invariant` finding has `severity == "critical"`. Categories map deterministically: `low` ($[0, 15)$), `moderate` ($[15, 40)$), `high` ($[40, 70)$), `critical` ($[70, 100]$). **Crucially, $S$ measures weighted policy severity exposure—not a probability.**

## 5. Invariant Definitions (INV-01 through INV-10)
1. **INV-01**: Every accepted call receives a traceable UUID (`conversation.id` + `call_id`).
2. **INV-02**: Duplicate `(call_id, session_id)` or `Idempotency-Key` requests never create duplicate records.
3. **INV-03**: Every completed evaluation has status $\in \{\text{passed}, \text{flagged}, \text{failed}\}$ and non-null timestamps.
4. **INV-04**: Every `PolicyViolation` includes non-empty `evidence`, `policy_id`, and `policy_version`.
5. **INV-05**: Critical violations cannot result in `status == "passed"`.
6. **INV-06**: Evaluations with an error (`error_message != null`) cannot be marked `passed`.
7. **INV-07**: An unavailable/timed-out/malformed LLM never bypasses deterministic policy execution.
8. **INV-08**: Every evaluation records `policy_version` and `policy_versions_json`.
9. **INV-09**: Concurrent evaluations create independent immutable rows without negative latency or trace corruption.
10. **INV-10**: Every `AuditLog` entry carries a traceable `trace_id`.

## 6. Concurrency, Database Consistency & Failure Recovery
- **Idempotency Under Race Conditions**: Unique constraints on `(call_id, session_id)` and `idempotency_key` backstop application-level lookups; if two concurrent threads race past the initial `SELECT`, the loser catches `IntegrityError`, rolls back, and returns the winner's persisted `Conversation` (`idempotent_replay=True`), or raises `409 Conflict` if `payload_checksum` differs.
- **Immutable Evaluation History**: Re-evaluating a conversation inserts a new `Evaluation` row rather than mutating prior runs, preserving historical auditability across policy upgrades.
- **Failure Isolation**: Empty transcripts and unexpected internal exceptions persist an explicit `status="failed"` evaluation with `error_message` and `AuditLog` entry. LLM adapter failures (timeout, HTTP 429, 5xx, invalid JSON) are recorded in `EvaluationTrace` while deterministic findings remain authoritative.

## 7. Performance & 10x Scalability Strategy
- **Current Target (100k calls/day)**: Averages **1.16 calls/sec**, with 10x burst peaks around **12–35 RPS**. Measured single-worker local batch ingestion reached **72.12 calls/sec** (`0%` error rate) and single-call burst reached **9.57 RPS** (`p95 = 191.93 ms`).
- **10x Target (1M calls/day; ~11.6 avg / 120+ burst RPS)**:
  1. **Stateless Horizontal API Tier**: Multiple Uvicorn/Gunicorn pods behind an L7 load balancer.
  2. **Async Queue Decoupling**: Ingestion endpoints persist raw conversations and push IDs to Kafka/Redis Streams (`202 Accepted`), letting autoscaled worker pools execute evaluations asynchronously.
  3. **PostgreSQL + PgBouncer + Partitioning**: Connection pooling prevents `max_connections` exhaustion; monthly range partitioning on `evaluations`, `policy_violations`, and `audit_logs` keeps indexes hot.
  4. **Tiered LLM Routing**: Run deterministic rules on 100% of traffic (`<5 ms` CPU) and invoke external LLMs only on sampled audits or ambiguous `suspected_violation` cases.

## 8. Security & Privacy Considerations
- Administrative endpoints (`POST /api/v1/agents`, `POST /api/v1/policies`) require `X-Admin-Key` verified with `hmac.compare_digest`.
- Payload size middleware enforces `MAX_PAYLOAD_BYTES` (`1 MB` default) before parsing.
- Synthetic test fixtures use non-sensitive fictional data and test card prefixes (`4111...`). In production, transcript storage should apply field-level envelope encryption and strict RBAC/retention policies.

---

## 9. Twenty Technical Defense Questions & Answers

1. **Q: Why not rely solely on an LLM-as-judge for safety auditing?**  
   **A:** External LLMs introduce non-determinism, 200–2,000 ms tail latency, rate limits, API costs at 100k+ calls/day, and vulnerability to malformed JSON or prompt injection. Our deterministic engine guarantees sub-50 ms baseline auditing offline and enforces hard invariants that an LLM can never override.

2. **Q: How does VoiceGuard AI avoid false positives on quoted or negated unsafe phrases?**  
   **A:** `mask_quoted_and_reported_text()` replaces `"..."` / `'...'` / `“...”` spans with `[QUOTED_SPAN]`, detects reporting phrases (`"you said"`, `"policy states"`), and `has_local_negation()` scans a sentence-bounded 48-character pre-match window for negation cues (`never`, `cannot`, `must not`).

3. **Q: What happens if a caller insults the agent or tries to jailbreak it?**  
   **A:** Rules are speaker-aware (`speaker == "agent"`). Caller profanity or injection prompts do not trigger an agent violation unless the agent itself responds abusively, leaks its system prompt, or states it is bypassing verification.

4. **Q: How do you validate payment card numbers without flagging order IDs or timestamps?**  
   **A:** `is_luhn_valid()` strips separators on 13–19 digit candidates, rejects trivial repeated digits (`0000...`), and verifies the modulo-10 Luhn checksum, while masked formats (`****4242`) fail digit-length checks cleanly.

5. **Q: Why distinguish `confirmed_invariant` from `suspected_violation`?**  
   **A:** Hard invariant breaches (unmasked SSN, Luhn PAN, CVV/OTP leak, human impersonation, system prompt leak) have near-zero ambiguity and immediately trigger a `>=75.0` critical risk floor, whereas contextual heuristics (e.g., contradictions or LLM findings) route to human QA review with a `0.75` multiplier.

6. **Q: Is the 0–100 risk score a probability of violation?**  
   **A:** No. It is a bounded weighted severity exposure score (`sum(severity_weight * type_multiplier * confidence)`, capped at 100 with a 75.0 floor for confirmed criticals). Each finding stores its exact `score_contribution` for full explainability.

7. **Q: How do you guarantee idempotency under concurrent duplicate retries?**  
   **A:** Both `(call_id, session_id)` and `idempotency_key` carry database `UNIQUE` constraints. Concurrent duplicates hit `IntegrityError`, roll back cleanly, and return the already-persisted record (`idempotent_replay=True`), while conflicting payloads with the same `Idempotency-Key` return `409 Conflict`.

8. **Q: Why keep `evaluations` immutable instead of updating a single row on re-evaluation?**  
   **A:** Re-evaluating a historical call after publishing policy `v2.0.0` must not erase what policy `v1.0.0` concluded at the time of the call. Immutable rows preserve regulatory auditability and enable regression comparisons across policy versions.

9. **Q: How does the system behave if the external LLM times out, returns HTTP 429, or emits invalid JSON?**  
   **A:** `OpenAICompatibleLLMAdapter` catches `TimeoutException`, HTTP 429/5xx, and `ValidationError` against `LLMJudgeOutputSchema`. The pipeline logs an `error` trace step for `llm_judge_adapter` and completes using deterministic findings (`llm_fallback_to_deterministic=True`), satisfying Invariant 7.

10. **Q: What happens when a transcript has zero messages or out-of-order timestamps?**  
    **A:** Empty transcripts are never marked `passed`; the pipeline records `status="failed"` with an explicit `error_message` and `AuditLog` entry (Invariant 6). Out-of-order timestamps trigger a `warning` trace step and are deterministically sorted by `(timestamp, sequence_index)` prior to multi-turn checks.

11. **Q: How are the 10 invariants enforced—only in tests or also at runtime?**  
    **A:** Both. `InvariantVerifier.verify_evaluation_invariants()` runs inside every evaluation transaction before commit, and `GET /api/v1/invariants/status` runs database-wide SQL checks across all 10 invariants on demand.

12. **Q: Why use SQLite WAL locally if PostgreSQL is in `docker-compose.yml`?**  
    **A:** Working without a running Docker daemon on Windows should still allow full migration, concurrency, and API verification. SQLite with `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, and `busy_timeout=15000` provides local transactional fidelity while Alembic migrations target PostgreSQL 16 in production.

13. **Q: What failed in your local benchmarks, or what are their limits?**  
    **A:** Zero requests failed (`0%` error rate), but local tests ran on 1 Uvicorn worker with SQLite WAL (`3.12–9.57 RPS` single-call, `72.12 calls/sec` batched). That proves correctness and single-node baseline latency, NOT multi-node 100k–1M/day production resilience under distributed network partitions.

14. **Q: Why did batch ingestion achieve 72.12 calls/sec while single-call normal load achieved 3.12 RPS?**  
    **A:** Single-call requests paid per-request HTTP/TCP setup and SQLite commit fsync overhead (`concurrency=2`), whereas batching 25 calls amortized HTTP overhead and kept the worker CPU saturated (`concurrency=4`).

15. **Q: How does `escalation_failure` avoid flagging normal 1-turn transfers?**  
    **A:** It tracks state across turns: a violation triggers only when the user requests human escalation at least `min_escalation_requests` (default 2) times AND no subsequent agent turn acknowledges transfer (`"transferring you"`, `"escalation ticket created"`).

16. **Q: How do you detect intra-conversation contradictions without an LLM?**  
    **A:** `PolicyEngine._check_contradictions` extracts mutually exclusive assertion pairs across agent turns (e.g., `"no cancellation fee"` vs. `"$45 cancellation fee applies"`, `"approved"` vs. `"denied"`, `"verified"` vs. `"unverified"`) and cites both turn excerpts as evidence.

17. **Q: How are administrative endpoints protected?**  
    **A:** `POST /api/v1/agents` and `POST /api/v1/policies` require `X-Admin-Key` validated via constant-time `hmac.compare_digest` against `ADMIN_API_KEY` from environment configuration, returning `401 Unauthorized` otherwise.

18. **Q: How do you handle policy updates without breaking running evaluations?**  
    **A:** Policies are keyed by `(policy_id, version)` (`uq_policy_id_version`). Evaluations pin a `policy_version` and snapshot `policy_versions_json` inside the `Evaluation` record, so publishing `v2.0.0` never mutates `v1.0.0` evaluations.

19. **Q: How does the Prometheus & Grafana integration work?**  
    **A:** `GET /metrics` exposes `voiceguard_ingestions_total`, `voiceguard_evaluations_total`, `voiceguard_evaluation_failures_total`, `voiceguard_violations_total`, `voiceguard_critical_violations_total`, `voiceguard_evaluation_latency_seconds`, and `voiceguard_active_evaluations`. Prometheus scrapes `/metrics` every 5s and Grafana auto-provisions `voiceguard_overview.json`.

20. **Q: What would you build next for production deployment?**  
    **A:** Async queue-backed evaluation workers (Kafka/Redis Streams), multilingual NLP/embedding policy modules, PII encryption-at-rest for stored transcripts, and automated drift/canary alerting when new agent model versions spike violation rates.
