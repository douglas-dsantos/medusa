#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

DB_URL="${DATABASE_URL:-sqlite:///./medusa_dev.db}"
API_HOST="${MEDUSA_API_HOST:-127.0.0.1}"
API_PORT="${MEDUSA_API_PORT:-8000}"
WEB_HOST="${MEDUSA_WEB_HOST:-127.0.0.1}"
WEB_PORT="${MEDUSA_WEB_PORT:-5173}"
DEV_USERNAME="${MEDUSA_DEV_USERNAME:-researcher}"
DEV_ROLE="${MEDUSA_DEV_ROLE:-researcher}"
SKIP_SEED=0
SKIP_USER=0
WITH_GSE134986=0
PYTHON_BIN="${MEDUSA_PYTHON_BIN:-}"

usage() {
  cat <<'EOF'
Usage: scripts/run_local_platform.sh [options]

Starts the complete MEDUSA Research Platform (FastAPI backend + React/Vite web UI)
from any working directory with idempotent Alembic migrations and local seeding.

Options:
  --db-url URL          SQLAlchemy DATABASE_URL (default: sqlite:///./medusa_dev.db)
  --api-host HOST       FastAPI bind host (default: 127.0.0.1)
  --api-port PORT       FastAPI bind port (default: 8000)
  --web-host HOST       Vite bind host (default: 127.0.0.1)
  --web-port PORT       Vite bind port (default: 5173)
  --username USER       Local operator username to ensure (default: researcher)
  --role ROLE           Role for new user if created: viewer|researcher|curator|admin (default: researcher)
  --python PATH         Python interpreter inside MEDUSA environment
  --skip-seed           Skip idempotent domain + synthetic demo seed
  --skip-user           Skip local operator account bootstrap
  --with-gse134986      Populate empirical GSE134986 bundle + synthetic multi-omics demos
  -h, --help            Show this message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --db-url) DB_URL="$2"; shift 2 ;;
    --api-host) API_HOST="$2"; shift 2 ;;
    --api-port) API_PORT="$2"; shift 2 ;;
    --web-host) WEB_HOST="$2"; shift 2 ;;
    --web-port) WEB_PORT="$2"; shift 2 ;;
    --username) DEV_USERNAME="$2"; shift 2 ;;
    --role) DEV_ROLE="$2"; shift 2 ;;
    --python) PYTHON_BIN="$2"; shift 2 ;;
    --skip-seed) SKIP_SEED=1; shift ;;
    --skip-user) SKIP_USER=1; shift ;;
    --with-gse134986) WITH_GSE134986=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

resolve_python() {
  if [[ -n "$PYTHON_BIN" ]]; then
    echo "$PYTHON_BIN"
    return 0
  fi
  if [[ -n "${VIRTUAL_ENV:-}" && -x "${VIRTUAL_ENV}/bin/python" ]]; then
    echo "${VIRTUAL_ENV}/bin/python"
    return 0
  fi
  if [[ -x "${HOME}/.venvs/medusa/bin/python" ]]; then
    echo "${HOME}/.venvs/medusa/bin/python"
    return 0
  fi
  if [[ -x "${REPO_ROOT}/.venv/bin/python" ]]; then
    echo "${REPO_ROOT}/.venv/bin/python"
    return 0
  fi
  if command -v python3 >/dev/null 2>&1; then
    command -v python3
    return 0
  fi
  echo "Unable to locate Python >= 3.11 for MEDUSA. Pass --python /path/to/python." >&2
  exit 2
}

PYTHON_BIN="$(resolve_python)"
PY_BIN_DIR="$(dirname "$PYTHON_BIN")"

if ! command -v npm >/dev/null 2>&1; then
  if [[ -d "${HOME}/.gemini/antigravity/bin" ]]; then
    export PATH="${HOME}/.gemini/antigravity/bin:${PATH}"
  fi
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "npm was not found in PATH (needed for apps/web Vite server)." >&2
  exit 2
fi

if [[ ! -d "${REPO_ROOT}/apps/web/node_modules" ]]; then
  echo "[medusa] Installing frontend dependencies in apps/web..." >&2
  npm --prefix "${REPO_ROOT}/apps/web" ci --no-audit --no-fund
fi

export DATABASE_URL="$DB_URL"
export PYTHONPATH="${REPO_ROOT}/src${PYTHONPATH:+:${PYTHONPATH}}"

if [[ -z "${MEDUSA_JWT_SECRET_KEY:-}" || "${#MEDUSA_JWT_SECRET_KEY}" -lt 32 || "${MEDUSA_JWT_SECRET_KEY}" == *"CHANGE-ME"* || "${MEDUSA_JWT_SECRET_KEY}" == *"REPLACE"* ]]; then
  export MEDUSA_JWT_SECRET_KEY="$("$PYTHON_BIN" -c 'import secrets; print(secrets.token_urlsafe(32))')"
  echo "[medusa] Using ephemeral MEDUSA_JWT_SECRET_KEY for this local session."
fi

DEFAULT_ORIGINS="http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:4173,http://localhost:4173,http://${WEB_HOST}:${WEB_PORT}"
export MEDUSA_CORS_ORIGINS="${MEDUSA_CORS_ORIGINS:-$DEFAULT_ORIGINS}"

echo "[medusa] Running Alembic migrations against ${DATABASE_URL}..."
"$PYTHON_BIN" -m alembic -c "${REPO_ROOT}/alembic.ini" upgrade head

BOOTSTRAP_ARGS=(--username "$DEV_USERNAME" --role "$DEV_ROLE")
if [[ "$SKIP_SEED" -eq 1 ]]; then
  BOOTSTRAP_ARGS+=(--skip-demo-seed)
fi
if [[ "$SKIP_USER" -eq 1 ]]; then
  BOOTSTRAP_ARGS+=(--skip-user)
fi
"$PYTHON_BIN" "${REPO_ROOT}/scripts/bootstrap_local.py" "${BOOTSTRAP_ARGS[@]}"
if [[ "$WITH_GSE134986" -eq 1 ]]; then
  "$PYTHON_BIN" "${REPO_ROOT}/scripts/populate_dev_workbench.py" --db-url "$DATABASE_URL"
fi

API_PID=""
WEB_PID=""

stop_tree() {
  local pid="$1"
  if [[ -z "$pid" ]]; then
    return 0
  fi
  if command -v pgrep >/dev/null 2>&1; then
    local child
    while read -r child; do
      [[ -n "$child" ]] && stop_tree "$child"
    done < <(pgrep -P "$pid" 2>/dev/null || true)
  fi
  if kill -0 "$pid" 2>/dev/null; then
    kill -TERM "$pid" 2>/dev/null || true
  fi
}

cleanup() {
  local code=$?
  trap - INT TERM EXIT
  stop_tree "${WEB_PID:-}"
  stop_tree "${API_PID:-}"
  wait "${WEB_PID:-}" 2>/dev/null || true
  wait "${API_PID:-}" 2>/dev/null || true
  exit "$code"
}
trap cleanup INT TERM EXIT

UVICORN_CMD=("$PYTHON_BIN" -m uvicorn medusa.api.main:app --host "$API_HOST" --port "$API_PORT")
if [[ -x "${PY_BIN_DIR}/uvicorn" ]]; then
  UVICORN_CMD=("${PY_BIN_DIR}/uvicorn" medusa.api.main:app --host "$API_HOST" --port "$API_PORT")
fi

echo "[medusa] Starting FastAPI backend on http://${API_HOST}:${API_PORT}..."
"${UVICORN_CMD[@]}" &
API_PID=$!

for attempt in $(seq 1 40); do
  if ! kill -0 "$API_PID" 2>/dev/null; then
    echo "[medusa] FastAPI exited unexpectedly during startup." >&2
    wait "$API_PID" || true
    exit 1
  fi
  if "$PYTHON_BIN" -c "import urllib.request; urllib.request.urlopen('http://${API_HOST}:${API_PORT}/', timeout=1)" >/dev/null 2>&1; then
    break
  fi
  if [[ "$attempt" -eq 40 ]]; then
    echo "[medusa] FastAPI did not become ready at http://${API_HOST}:${API_PORT}/" >&2
    exit 1
  fi
  sleep 0.5
done

echo "[medusa] Starting Vite Web UI (apps/web) on http://${WEB_HOST}:${WEB_PORT}..."
VITE_API_TARGET="http://${API_HOST}:${API_PORT}" \
  npm --prefix "${REPO_ROOT}/apps/web" run dev -- --host "$WEB_HOST" --port "$WEB_PORT" &
WEB_PID=$!

echo
echo "=================================================================="
echo "  MEDUSA Research Platform Ready (Research Prototype Only)"
echo "  Web Workbench : http://${WEB_HOST}:${WEB_PORT}"
echo "  API Swagger   : http://${API_HOST}:${API_PORT}/docs"
echo "  API Root      : http://${API_HOST}:${API_PORT}/"
echo "  Clinical Use  : BLOCKED (clinical_use_authorized = false, G5 blocked)"
echo "  Press Ctrl+C to stop both services cleanly."
echo "=================================================================="
echo

while kill -0 "$API_PID" 2>/dev/null && kill -0 "$WEB_PID" 2>/dev/null; do
  sleep 1 &
  wait "$!" || break
done

# If either child process exited unexpectedly, tear down its sibling cleanly instead of hanging in wait().
stop_tree "${WEB_PID:-}"
stop_tree "${API_PID:-}"
wait "${API_PID:-}" 2>/dev/null || true
wait "${WEB_PID:-}" 2>/dev/null || true
