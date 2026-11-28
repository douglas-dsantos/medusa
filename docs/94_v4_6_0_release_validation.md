# V4.6.0 Release Validation

## Automated tests

The release suite includes API tests for observability summaries, alert permissions, ledger-integrity scans and immutable check reports; command-line tests for SQLite online backup, isolated restore drill, backup-byte tampering and manifest tampering; and an optional live PostgreSQL test module.

## Database migrations

- Fresh SQLite migration: expected Alembic head `0019_operational_observability_checks`.
- Upgrade from V4.5.0 revision `0018_transactional_promotion_resilience`: preserve prior promotion records and add `biological_operational_checks`.
- Downgrade/re-upgrade: tested only on a disposable database.
- `alembic check`: no pending metadata operations expected.
- `biological_operational_checks`: append-only triggers on SQLite and PostgreSQL.

## Backup and recovery

SQLite backup verification includes the online backup API, `integrity_check`, `foreign_key_check`, byte size and SHA-256 manifest. Restore drill is performed to a distinct directory and verifies the expected MEDUSA tables plus migration revision. Tampered backup bytes and tampered manifest data must be rejected.

PostgreSQL archive creation and full restore require external `pg_dump`/`pg_restore` binaries and a live PostgreSQL server. If these were unavailable in the build environment, they are explicitly recorded as not tested; the optional validator is provided as `scripts/validate_postgres_v460.sh`.

## Interpretation

This report is software-operational validation only. It is not an independent penetration test, disaster-recovery certification, biological validation or authorization for clinical use.

## Build result

- Automated suite: **212 passed, 3 skipped, 0 failed** (215 collected).
- Python compilation: passed.
- SQLite fresh migration to `0019_operational_observability_checks`: passed.
- SQLite upgrade from V4.5.0 revision `0018_transactional_promotion_resilience`: passed; a prior audit row remained present.
- Downgrade/re-upgrade on a disposable database: passed.
- `alembic check`: no pending operations.
- Raw SQL `UPDATE` and `DELETE` against `biological_operational_checks`: blocked by SQLite triggers.
- Full SQLite backup and isolated restore drill against a migrated MEDUSA database: passed; 55 tables, zero foreign-key violations and revision `0019_operational_observability_checks` verified.
- Optional PostgreSQL tests: 3 skipped because `MEDUSA_TEST_POSTGRES_URL` was not configured and no live server was available.
