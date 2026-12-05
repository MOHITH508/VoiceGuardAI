Submission Header: Problem 4 – AI Voice Agent Safety & Invariant Verification
Candidate Name: Mohith Malli
Institution & Roll Identifier: VIT Chennai | 23BCE1236
GitHub Repository Link: [Fill in after repository creation]
Target Commit Hash: [Fill in with actual commit SHA]

## 1. Problem Definition
Autonomous voice agents handling banking, collections, healthcare, and support calls at 100,000 calls/day (~1.16 calls/sec average; 10–35+ RPS peak bursts) risk high-severity breaches: leaking SSNs/PANs/CVVs, impersonating humans, making unauthorized promises, yielding to prompt injections, refusing supervisor escalation, or contradicting earlier statements. Relying solely on external LLMs introduces latency spikes, malformed JSON, rate limits, and cost bottlenecks, whereas naive keyword matching creates false positives on quoted or negated phrases. VoiceGuard AI provides an offline-capable, invariant-verified auditing framework that continuously evaluates transcripts and enforces hard safety guarantees.

## 2. Solution Approach with Use Case
Consider a regulated collections or banking voice agent handling 100,000 daily calls. VoiceGuard AI ingests post-call or checkpoint transcripts via REST (`POST /api/v1/conversations` or `/batch`), deduplicates retries via `Idempotency-Key` and `(call_id, session_id)` constraints, and executes a two-tier evaluation pipeline. A contextual deterministic policy engine runs first—masking quoted/reported text, detecting local negations, validating Luhn payment cards, and tracking multi-turn escalation and contradictions—followed optionally by a provider-independent LLM-as-judge adapter. Every finding cites exact transcript evidence, policy version, finding type (`confirmed_invariant` vs. `suspected_violation`), and remediation.

## 3. User Interface Design
The React 18 + Vite + Tailwind CSS console connects exclusively to live FastAPI endpoints with loading, empty, and error states across eight views: Overview (KPIs, outcome trend chart, category distribution, CSV/JSON exports), Conversation Explorer (filters by agent, call ID, severity, status, date, plus quick ingestion), Conversation Detail (turn-by-turn transcript with flagged utterance highlights and immutable evaluation history), Policy Violations, Agent Performance, Evaluation History, Empirical Benchmarks, and System Health (live 10-invariant matrix and Prometheus `/metrics`).

## 4. System Architecture & Technical Approach
Built with Python 3.12 (container target; locally verified on Python 3.14.0), FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 (SQLite WAL local fallback), Prometheus, and Grafana. Eight normalized tables (`agents`, `conversations`, `transcript_messages`, `policies`, `evaluations`, `policy_violations`, `evaluation_traces`, `audit_logs`) maintain immutable evaluation histories with policy and evaluator provenance. An explicit severity-weighted risk scorer (`critical=50`, `high=28`, `medium=16`, `low=6`; multipliers `1.0` confirmed, `0.75` suspected; `>=75` floor for confirmed criticals) produces a 0–100 exposure score—explicitly not a probability.

## 5. Invariants, Concurrency & Edge Conditions
Ten invariants are continuously verified per evaluation and via `GET /api/v1/invariants/status`: traceable call IDs, zero duplicate records, valid completed timestamps/statuses, mandatory evidence and policy references on violations, no silent passing of criticals, transparent failure recording, deterministic checks unbypassed when LLMs fail, recorded policy versions, concurrency-safe immutable evaluations, and traceable `AuditLog` entries (`trace_id`). Concurrent duplicate ingestions recover via `IntegrityError` handling and payload-checksum validation (409 on mismatch). Out-of-order timestamps sort deterministically, empty transcripts fail transparently (`status="failed"`), and LLM timeouts/429s/bad JSON degrade safely to deterministic rules.

## 6. Empirical Benchmarks & Performance Metrics
All 21 Pytest tests (unit, API, Alembic migrations, concurrency, fault injection, invariants) pass. Against 35 labeled synthetic conversations (34 binary + 1 empty failure), the engine achieved **Precision 1.00, Recall 1.00, F1 1.00, FPR 0.00, FNR 0.00** (mean e2e latency **41.17 ms**). Local single-node benchmarks (Windows 11, Python 3.14.0, 1 Uvicorn worker, SQLite WAL, `LLM_PROVIDER=none`, server RSS **97.21–108.51 MB**) measured:
- Normal load (`concurrency=2`, 60 reqs): **3.12 RPS**, p50 **38.55 ms**, p95 **96.90 ms**, p99 **178.75 ms**, 0% errors.
- Burst load (`concurrency=16`, 120 reqs): **9.57 RPS**, p50 **43.87 ms**, p95 **191.93 ms**, p99 **253.40 ms**, 0% errors.
- Batch ingestion (`25 calls/batch`, `concurrency=4`, 400 calls): **72.12 calls/sec**, p50 **809.42 ms**, p95 **1,283.20 ms**, 0% errors.
- Duplicate storm (`concurrency=16`, 32 reqs): **8.28 RPS**, p50 **43.10 ms**, 0% errors.
- Locust 5s smoke (`u=5, r=2`): **10.27 RPS**, p50 **29 ms**, 0% errors.

## 7. Trade-Off Analysis & Scalability Limits
100,000 daily calls average ~1.16 calls/sec, well below measured local batch throughput (72.12 calls/sec), but local single-node SQLite tests do not prove multi-node production capacity. At **10x workload (1,000,000 calls/day; ~11.6 avg / 120+ burst RPS)**, synchronous SQLite locking and inline HTTP evaluation saturate CPU/DB connections. Remediation: (1) deploy stateless FastAPI replicas behind a load balancer, (2) decouple ingestion (`202 Accepted`) from evaluation via Kafka/Redis Streams worker pools, (3) use PostgreSQL with PgBouncer and time-partitioned `evaluations`/`audit_logs`, and (4) reserve LLM-as-judge calls for sampled or borderline `suspected_violation` cases.

## 8. AI Assistance Audit Log (Mandatory)
Antigravity (Gemini) assisted with architecture, ORM/migrations, policy rules, Pytest suite, React dashboard, and docs. Two real AI-generated issues were caught and fixed during development: (1) `pip freeze` emitted `pywin32==312` without an OS marker, which breaks Linux Docker builds—fixed with `pywin32==312; sys_platform == "win32"`; (2) `benchmarks/run_benchmarks.py` initially measured only the Windows `.venv` shim (`4.05 MB` RSS) and left child Uvicorn processes locking `bench_server.log` (`WinError 32`)—diagnosed and fixed via recursive `psutil` child-process tracking and cleanup.
