#!/usr/bin/env bash
# Production entrypoint for the API container.
#
# 1. Bring the database schema up to date (idempotent - safe to run every boot).
# 2. Start uvicorn with NO reload and a SINGLE worker (the in-process scheduler
#    must not be started more than once).
#
# NOTE: if you ever run more than one API instance, disable the scheduler on all
# but one instance (or move it out of process) BEFORE scaling, otherwise cost
# syncs / reviews / anomaly alerts will fire multiple times.
set -euo pipefail

echo "[entrypoint] Running database migrations (alembic upgrade head)..."
alembic upgrade head

echo "[entrypoint] Starting API (uvicorn, no reload, single worker)..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
