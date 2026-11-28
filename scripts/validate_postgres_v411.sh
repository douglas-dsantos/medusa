#!/usr/bin/env bash
set -euo pipefail

if [[ "${MEDUSA_POSTGRES_DISPOSABLE:-}" != "1" ]]; then
  echo "Refusing to migrate or test a database not explicitly marked disposable." >&2
  echo "Set MEDUSA_POSTGRES_DISPOSABLE=1 only for a dedicated disposable PostgreSQL database." >&2
  exit 2
fi
if [[ -z "${MEDUSA_TEST_POSTGRES_URL:-}" ]]; then
  echo "Set MEDUSA_TEST_POSTGRES_URL to the disposable PostgreSQL database URL." >&2
  exit 2
fi

export DATABASE_URL="$MEDUSA_TEST_POSTGRES_URL"
export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}"

python -m alembic upgrade head
python -m alembic check

python - <<'PY'
import os
from sqlalchemy import create_engine, inspect, text

url = os.environ["MEDUSA_TEST_POSTGRES_URL"]
engine = create_engine(url, pool_pre_ping=True)
expected = {
    "biological_mechanism_map_snapshots": {
        "snapshot_id", "scope_type", "filters_json", "snapshot_json",
        "snapshot_digest", "created_by", "created_at",
    },
    "biological_mechanistic_hypothesis_candidates": {
        "candidate_id", "edge_id", "mechanism_code", "source_domain_code",
        "target_domain_code", "context_classification", "relation_type",
        "registered_causal_status", "candidate_status", "hypothesis_statement",
        "evidence_ids", "review_context_json", "supporting_evidence_ids",
        "contradictory_evidence_ids", "missing_requirements", "limitations",
        "input_digest", "created_by", "created_at",
    },
}
try:
    with engine.connect() as conn:
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert revision == "0024_mechanism_centered_evidence_maps", revision
        inspector = inspect(conn)
        tables = set(inspector.get_table_names())
        for table, required in expected.items():
            assert table in tables, f"missing table: {table}"
            columns = {c["name"] for c in inspector.get_columns(table)}
            assert required.issubset(columns), f"missing columns in {table}: {required - columns}"

        triggers = conn.execute(text("""
            SELECT c.relname AS table_name, t.tgname AS trigger_name
            FROM pg_trigger t
            JOIN pg_class c ON c.oid = t.tgrelid
            WHERE NOT t.tgisinternal
              AND c.relname IN (
                'biological_mechanism_map_snapshots',
                'biological_mechanistic_hypothesis_candidates'
              )
        """)).mappings().all()
        trigger_set = {(r["table_name"], r["trigger_name"]) for r in triggers}
        for table in expected:
            assert (table, f"trg_{table}_no_update_delete") in trigger_set, f"missing immutable trigger for {table}"
        print("PostgreSQL schema, revision and immutable triggers: OK")
finally:
    engine.dispose()
PY

echo "PostgreSQL V4.11 schema validation completed."
