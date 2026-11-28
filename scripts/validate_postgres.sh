#!/usr/bin/env bash
set -euo pipefail

# Local PostgreSQL validation helper. Requires Docker Compose and project extras.
if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is required for this helper; start a PostgreSQL 16 server manually instead." >&2
  exit 2
fi

export POSTGRES_DB="${POSTGRES_DB:-medusa}"
export POSTGRES_USER="${POSTGRES_USER:-medusa}"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-}"
if [[ -z "$POSTGRES_PASSWORD" || "$POSTGRES_PASSWORD" == "local-only-change-me" ]]; then
  echo "Set a non-default POSTGRES_PASSWORD before running validation." >&2
  exit 2
fi

export DATABASE_URL="postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@127.0.0.1:${POSTGRES_PORT:-5432}/${POSTGRES_DB}"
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
python - <<'PY'
import os
from sqlalchemy import create_engine, inspect, text

engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
required = {
    "biological_network_promotion_execution_plans",
    "biological_network_promotion_execution_events",
    "biological_network_promotion_execution_idempotency",
    "biological_network_promotion_execution_leases",
    "biological_operational_checks",
}
with engine.connect() as connection:
    tables = set(inspect(connection).get_table_names())
    missing = required - tables
    if missing:
        raise SystemExit(f"Missing PostgreSQL tables: {sorted(missing)}")
    head = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    if head != "0019_operational_observability_checks":
        raise SystemExit(f"Unexpected Alembic head: {head}")
    triggers = connection.execute(text("""
        SELECT c.relname, t.tgname
        FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
        WHERE NOT t.tgisinternal
          AND c.relname='biological_operational_checks'
    """)).all()
    if not any("no_update_delete" in name for _, name in triggers):
        raise SystemExit("PostgreSQL append-only trigger was not found")
    print({"postgresql": "connected", "alembic_head": head,
           "required_tables": sorted(required), "operational_check_triggers": [x[1] for x in triggers]})
engine.dispose()
PY
pytest -q tests/test_postgres_v450_optional.py tests/test_postgres_v460_optional.py --disable-warnings
