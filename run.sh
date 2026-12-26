#!/usr/bin/env bash
set -euo pipefail

# Local single-command startup script for all three FoodFlow microservices.
# Usage: FOODFLOW_TIME=2026-11-20T21:30 ./run.sh

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Error: .venv not found. Run: python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

mkdir -p runtime/catalog runtime/ordering runtime/delivery logs

export SEED_DATA_DIR="${SEED_DATA_DIR:-${ROOT_DIR}/data}"
export CATALOG_URL="${CATALOG_URL:-http://127.0.0.1:8001}"
export ORDERING_URL="${ORDERING_URL:-http://127.0.0.1:8002}"
export DELIVERY_URL="${DELIVERY_URL:-http://127.0.0.1:8003}"
export HTTP_TIMEOUT_SECONDS="${HTTP_TIMEOUT_SECONDS:-3.0}"

PIDS=()
cleanup() {
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

DB_PATH="${ROOT_DIR}/runtime/catalog/catalog.db" LOG_PATH="${ROOT_DIR}/logs/catalog.log" \
  "$PYTHON_BIN" -m uvicorn services.catalog.main:create_app --factory --host 127.0.0.1 --port 8001 &
PIDS+=($!)

DB_PATH="${ROOT_DIR}/runtime/ordering/ordering.db" LOG_PATH="${ROOT_DIR}/logs/ordering.log" \
  "$PYTHON_BIN" -m uvicorn services.ordering.main:create_app --factory --host 127.0.0.1 --port 8002 &
PIDS+=($!)

DB_PATH="${ROOT_DIR}/runtime/delivery/delivery.db" LOG_PATH="${ROOT_DIR}/logs/delivery.log" \
  "$PYTHON_BIN" -m uvicorn services.delivery.main:create_app --factory --host 127.0.0.1 --port 8003 &
PIDS+=($!)

echo "FoodFlow services started (Catalog :8001, Ordering :8002, Delivery :8003). Press Ctrl+C to stop."
wait
