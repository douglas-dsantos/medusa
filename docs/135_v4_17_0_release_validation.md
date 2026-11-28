# 135 — V4.17.0 release validation

## Release

- Version: 4.17.0
- Release: Synthesis Protocol Registry & Analysis Plan Governance
- Alembic head: `0030_synthesis_protocol_governance`
- Base: V4.16.0

## New tables

1. `biological_evidence_synthesis_protocol_versions`
2. `biological_evidence_synthesis_protocol_amendments`
3. `biological_evidence_synthesis_analysis_plans`
4. `biological_evidence_synthesis_protocol_selections`
5. `biological_evidence_synthesis_protocol_selection_snapshots`

All five tables are append-only with SQLite and PostgreSQL trigger definitions. PostgreSQL trigger installation has not been validated against a live server in this build.

## Automated tests

- Collected: 369
- Passed: 332
- Failed: 0
- Skipped: 37 (optional PostgreSQL integration tests requiring `MEDUSA_TEST_POSTGRES_URL`)
- V4.17.0-specific functional tests: 10 passed
- PostgreSQL-specific V4.17.0 optional tests: 5 skipped

Functional groups were run without overlap:

- Foundation, graph, imports, protocol workflows: 158 passed
- Longitudinal, mechanistic, operations: 99 passed
- Cohort, governance, appraisal and validation: 75 passed

## Database validation

- SQLite fresh upgrade: passed through revision 0030.
- Upgrade from original V4.16.0 ZIP: passed; two nodes, one edge, one evidence record and one result record were preserved.
- Downgrade/re-upgrade: passed on disposable SQLite database.
- `alembic check`: no pending operations.
- `PRAGMA integrity_check`: `ok`.
- `PRAGMA foreign_key_check`: zero violations.
- Direct SQL `UPDATE` and `DELETE`: blocked for all five new append-only tables; inserted rows remained present.
- PostgreSQL live validation: not run; no server configured.

## Scope limitations

No synthesis calculations, meta-analysis, effect pooling, data imputation, statistical transformations, or automated scientific consensus are performed. The protocol and selection registry preserves human decisions and exact source digests. Synthetic tests do not establish biological validity.
