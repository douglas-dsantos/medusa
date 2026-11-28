#!/usr/bin/env bash
set -euo pipefail

if [[ "${MEDUSA_POSTGRES_DISPOSABLE:-}" != "1" ]]; then
  echo "Refusing to migrate a database that is not explicitly marked disposable." >&2
  echo "Provision a disposable PostgreSQL 16 database and set MEDUSA_POSTGRES_DISPOSABLE=1." >&2
  exit 2
fi

if [[ -z "${MEDUSA_TEST_POSTGRES_URL:-}" ]]; then
  echo "Set MEDUSA_TEST_POSTGRES_URL to the disposable PostgreSQL database URL." >&2
  exit 2
fi

export DATABASE_URL="$MEDUSA_TEST_POSTGRES_URL"
export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}"
python -m alembic upgrade head
pytest -q -ra tests/test_postgres_v490_optional.py
