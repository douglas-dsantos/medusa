#!/usr/bin/env bash
set -euo pipefail

if [[ "${MEDUSA_POSTGRES_DISPOSABLE:-}" != "1" ]]; then
  echo "Refusing to migrate a database not explicitly marked disposable." >&2
  echo "Set MEDUSA_POSTGRES_DISPOSABLE=1 only for a disposable PostgreSQL database." >&2
  exit 2
fi
if [[ -z "${MEDUSA_TEST_POSTGRES_URL:-}" ]]; then
  echo "Set MEDUSA_TEST_POSTGRES_URL to the disposable PostgreSQL URL." >&2
  exit 2
fi
export DATABASE_URL="$MEDUSA_TEST_POSTGRES_URL"
export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}"
python -m alembic upgrade head
python -m alembic check
pytest -o addopts='' -q -ra tests/test_postgres_v412_optional.py
