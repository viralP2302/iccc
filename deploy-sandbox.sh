#!/usr/bin/env bash
# =============================================================================
# One-command sandbox deploy for a single Ubuntu VM.
#
#   Run from the repo root (the IAM_Agent/ folder) on the VM:
#     bash deploy-sandbox.sh
#
# It will:
#   1. Install Docker (+ compose plugin) if missing.
#   2. Create .env from .env.sandbox.example on first run and stop so you can
#      fill in the real values (secrets + the VM's public IP).
#   3. Build and start the full stack (postgres + api + web).
#   4. Show container status and tail the logs.
#
# Safe to re-run: step 3 rebuilds/updates in place.
# =============================================================================
set -euo pipefail

COMPOSE_FILE="docker-compose.prod.yml"

# --- 1. Docker -------------------------------------------------------------
if ! command -v docker >/dev/null 2>&1; then
  echo "[deploy] Installing Docker..."
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER" || true
  echo "[deploy] Docker installed."
fi

# --- 2. Env ----------------------------------------------------------------
if [ ! -f .env ]; then
  cp .env.sandbox.example .env
  echo ""
  echo "=========================================================================="
  echo "[deploy] Created .env from the sandbox template."
  echo "  EDIT .env now and set:"
  echo "    - POSTGRES_PASSWORD  (and the same password inside DATABASE_URL)"
  echo "    - API_SECRET_KEY, IAM_SKILL_SECRET   (run: openssl rand -hex 32)"
  echo "    - NEXT_PUBLIC_APP_URL / NEXT_PUBLIC_API_URL / ALLOWED_ORIGINS"
  echo "        = http://<THIS_VM_PUBLIC_IP>"
  echo ""
  echo "  Then re-run:  bash deploy-sandbox.sh"
  echo "=========================================================================="
  exit 1
fi

# --- 3. Build + start ------------------------------------------------------
echo "[deploy] Building and starting the stack (this can take a few minutes)..."
sudo docker compose -f "$COMPOSE_FILE" up -d --build

# --- 4. Status + logs ------------------------------------------------------
echo "[deploy] Container status:"
sudo docker compose -f "$COMPOSE_FILE" ps
echo ""
echo "[deploy] Tailing logs (Ctrl-C to stop; containers keep running)..."
sudo docker compose -f "$COMPOSE_FILE" logs -f --tail=50
