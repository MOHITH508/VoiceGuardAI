#!/usr/bin/env sh
set -eu

echo "[VoiceGuard] Applying Alembic migrations..."
alembic upgrade head

echo "[VoiceGuard] Seeding default policies & synthetic sample data..."
python scripts/seed_data.py

echo "[VoiceGuard] Starting Uvicorn API server..."
exec uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --workers "${UVICORN_WORKERS:-2}"
