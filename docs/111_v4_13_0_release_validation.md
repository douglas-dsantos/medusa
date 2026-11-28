# 111 — V4.13.0 release validation

- Automated suite: 298 passed, 24 skipped; skipped cases are optional PostgreSQL integration tests because `MEDUSA_TEST_POSTGRES_URL` was not configured.
- Python compileall: passed.
- SQLite fresh migration: passed through Alembic revision `0026_context_ontology_cohort_comparability`.
- SQLite upgrade from the original V4.12.0 archive: passed; a pre-existing V4.12.0 evidence record and its aggregate context remained present with their original fields and digests.
- SQLite downgrade to `0025_temporal_contextual_evidence` and re-upgrade: passed on a disposable database.
- `alembic check`: no pending operations.
- `PRAGMA integrity_check`: `ok`.
- `PRAGMA foreign_key_check`: zero violations.
- Direct SQLite checks: `UPDATE` and `DELETE` were blocked on each of the four new append-only tables while inserted rows remained present. The life-stage mapping database check rejected a row without a taxon.
- API tests cover independent mapping review, latest-review precedence, taxon-specific life-stage mappings, cohort count consistency, missingness denominator validation, aggregate-only payload rejection, attrition calculations, exact and non-exact ontology mappings, cross-species partial classification, tissue conflicts, insufficient context and digest-verified assessments.
- PostgreSQL live validation: not run; five V4.13 PostgreSQL tests were skipped because a real server URL was unavailable.

All automated data fixtures are synthetic. This release validates software behavior, not the biological correctness of any ontology mapping, cohort record or scientific conclusion.
