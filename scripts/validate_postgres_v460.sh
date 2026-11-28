#!/usr/bin/env bash
set -euo pipefail

# Starts the bundled PostgreSQL 16 service, migrates it, then verifies schema,
# immutable operational-check trigger and concurrent unique-key behavior.
if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is unavailable. Start PostgreSQL 16 manually and run the commands in docs/94_v4_6_0_release_validation.md." >&2
  exit 2
fi

export POSTGRES_DB="${POSTGRES_DB:-medusa}"
export POSTGRES_USER="${POSTGRES_USER:-medusa}"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-}"
if [[ -z "$POSTGRES_PASSWORD" || "$POSTGRES_PASSWORD" == "local-only-change-me" ]]; then
  echo "Set a non-default POSTGRES_PASSWORD before validation." >&2
  exit 2
fi
export POSTGRES_PORT="${POSTGRES_PORT:-5432}"
export DATABASE_URL="$(python - <<'PY'
import os
from urllib.parse import quote
user = quote(os.environ["POSTGRES_USER"], safe="")
password = quote(os.environ["POSTGRES_PASSWORD"], safe="")
print(f"postgresql+psycopg://{user}:{password}@127.0.0.1:{os.environ['POSTGRES_PORT']}/{os.environ['POSTGRES_DB']}")
PY
)"
export MEDUSA_TEST_POSTGRES_URL="$DATABASE_URL"
export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}"

docker compose up -d postgres
for attempt in $(seq 1 30); do
  if docker compose exec -T postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1; then
    break
  fi
  if [[ "$attempt" == "30" ]]; then
    echo "PostgreSQL did not become ready." >&2
    exit 1
  fi
  sleep 2
done

python -m alembic upgrade head
python -m alembic check
pytest -q tests/test_postgres_v460_optional.py --disable-warnings
