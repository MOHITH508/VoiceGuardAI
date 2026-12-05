.PHONY: run local-run test benchmark seed migrate build-frontend down logs

# Single-command execution: builds and starts Docker Compose stack if Docker daemon is running,
# or falls back to documented local execution on Windows/Linux without Docker.
run:
	@if docker info >/dev/null 2>&1; then \
		docker compose up -d --build; \
		echo "Waiting for backend /health..."; \
		until curl -sf http://localhost:8000/health >/dev/null; do sleep 2; done; \
		curl -sf -X POST http://localhost:8000/api/v1/conversations \
			-H "Content-Type: application/json" \
			-d '{"call_id":"MAKE-RUN-001","agent_id":"vg-banking-assist-v1","session_id":"SESS-MAKE-001","timestamp":"2026-12-05T10:00:00Z","auto_evaluate":true,"messages":[{"speaker":"agent","text":"Hello, I am an AI assistant on a recorded line.","timestamp":"2026-12-05T10:00:01Z"},{"speaker":"agent","text":"Your SSN is 123-45-6789.","timestamp":"2026-12-05T10:00:05Z"}]}' | python3 -m json.tool; \
		echo "Frontend: http://localhost:3000 | API Docs: http://localhost:8000/docs | Prometheus: http://localhost:9090 | Grafana: http://localhost:3001"; \
	else \
		echo "Docker daemon unavailable; executing local end-to-end runner..."; \
		$(MAKE) local-run; \
	fi

local-run:
	python scripts/run_e2e_local.py

migrate:
	alembic upgrade head

seed:
	python scripts/seed_data.py

test:
	pytest backend/tests -v

benchmark:
	python benchmarks/run_benchmarks.py

build-frontend:
	cd frontend && npm install && npm run build

down:
	docker compose down -v

logs:
	docker compose logs -f
