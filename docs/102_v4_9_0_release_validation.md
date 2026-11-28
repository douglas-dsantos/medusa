# MEDUSA V4.9.0 — Release validation

## Release

- Version: `4.9.0`
- Alembic head: `0022_scientific_platform_governance`
- Base: V4.8.0 (`0021_operational_capacity_assessments`)
- New tables: `biological_data_contracts`, `biological_data_classifications`, `biological_governance_assessments`

## Automated tests

- Full test suite: **248 passed, 12 skipped**. The skipped cases are optional PostgreSQL tests because `MEDUSA_TEST_POSTGRES_URL` was not configured.

- Unit/API contract tests cover contract versioning and digest validation, admin-only activation, duplicate versions, classification attestation rules, supersession, role enforcement, insufficient-data reporting, actual dataset conformance and tampered external snapshot detection.
- PostgreSQL-specific tests are present but conditional on `MEDUSA_TEST_POSTGRES_URL`.

## SQLite migration checks

- Fresh install through `0022_scientific_platform_governance`: passed.
- Upgrade from `0021_operational_capacity_assessments`: passed.
- Existing biological domain row preserved: passed.
- Downgrade to `0021` and re-upgrade to `0022`: passed on a disposable validation database.
- `alembic check`: no pending operations.
- SQLite UPDATE and DELETE triggers: directly exercised against inserted rows in all three new tables; all six mutation attempts were blocked and all three rows remained present.

## PostgreSQL

No live PostgreSQL server or Docker runtime was available during this build. PostgreSQL is **not certified by this release**. `tests/test_postgres_v490_optional.py` and `scripts/validate_postgres_v490.sh` are provided for a disposable PostgreSQL 16 database. The script requires explicit `MEDUSA_POSTGRES_DISPOSABLE=1` before it runs migrations.

## Limitations

- Classification attestations do not establish legal or ethics compliance.
- Contract conformance is structural. It is limited to a maximum sample of 1,000 records per resource type; sampled results are labelled as such.
- No external source APIs were called to validate scientific records during this software release.
- This release does not enable clinical use.
