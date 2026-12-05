# AI Assistance Audit Log

## Tools Used
- **Antigravity Agentic IDE (Gemini)**: Assisted with project scaffolding, SQLAlchemy ORM/Alembic schema design, contextual policy engine implementation, Pytest test suite generation, React + Tailwind dashboard components, and documentation drafting.

## Contributions by Tool
- **Backend & Safety Engine**: Structured the 8-domain deterministic policy engine, linguistic quote/negation masking, Luhn card validator, provider-independent LLM adapter interface, 0–100 risk scorer, and 10-invariant verifier.
- **Testing & Benchmarking**: Built 21 automated Pytest tests (unit, API, Alembic migrations, concurrency, idempotency, fault injection, and 35-conversation labeled accuracy evaluation) plus the reproducible `benchmarks/run_benchmarks.py` runner and Locust load script.
- **Frontend & DevOps**: Built the 8-page React + Vite + Tailwind UI, Dockerfiles, Docker Compose stack, Prometheus/Grafana configurations, and local Windows fallback runner.

---

## Real AI-Generated Errors Identified & Corrected

### Example 1: Windows-Only Dependency Leak in `requirements.txt`
- **Issue**: Running `pip freeze > requirements.txt` inside the Windows virtual environment emitted `pywin32==312` without an OS environment marker.
- **How Identified**: Code review of `requirements.txt` prior to finalizing `Dockerfile` (`python:3.12-slim` Linux container).
- **Diagnosis**: `pywin32` only distributes Windows wheels and fails `pip install -r requirements.txt` on Linux Docker builds.
- **Correction**: Updated `requirements.txt` to gate the dependency with `pywin32==312; sys_platform == "win32"`.

### Example 2: Windows Process-Tree RSS & Subprocess Cleanup Bug in Benchmark Runner
- **Issue**: In the initial `benchmarks/run_benchmarks.py`, `psutil.Process(proc.pid).memory_info().rss` reported `4.05 MB` server memory, and subsequent cleanup raised `PermissionError: [WinError 32]` on `bench_server.log`.
- **How Identified**: Observed implausibly low `4.05 MB` RSS in benchmark output and caught `WinError 32` during test execution (`task-211`).
- **Diagnosis**: On Windows, `.venv\Scripts\python.exe` acts as a lightweight launcher shim that spawns the actual `python.exe` interpreter as a child process. Measuring only `proc.pid` captured the shim instead of the Uvicorn worker, and calling `proc.terminate()` killed only the shim while leaving the child Uvicorn process holding the open log file handle.
- **Correction**: Updated `benchmarks/run_benchmarks.py` and `scripts/run_e2e_local.py` to sum RSS across `parent.children(recursive=True)` (revealing the true `97.21–108.51 MB` RSS) and explicitly terminate all recursive child processes before closing the log handle.
