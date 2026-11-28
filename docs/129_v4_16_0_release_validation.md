# MEDUSA V4.16.0 — Release validation

## Release scope

Result-level evidence extraction, estimand fields, immutable links between extracted results and study appraisals, and a conservative synthesis-readiness screen.

## Scientific boundaries

- One source evidence record may have multiple distinct result records.
- Result estimates are stored as extracted; MEDUSA does not derive or pool them.
- Units, outcome concepts, taxon, timepoint, exposure and comparator are checked explicitly.
- No automatic unit conversion, meta-analysis, imputation, causal inference, or certainty grade is produced.
- A candidate result set is eligible only for human synthesis-protocol review, not automatic pooling.
- Test data are synthetic and do not establish biological validity.

## Persistence and migration

Alembic revision: `0029_result_level_evidence_synthesis`.

New append-only tables:

- `biological_evidence_results`
- `biological_evidence_result_appraisal_links`
- `biological_evidence_synthesis_readiness`

The migration uses metadata `checkfirst` creation and installs database-level immutable triggers for SQLite and PostgreSQL.

## PostgreSQL

Optional tests are in `tests/test_postgres_v416_optional.py`. A live PostgreSQL run requires a dedicated disposable database and `MEDUSA_TEST_POSTGRES_URL`; absent that configuration, those tests are skipped and PostgreSQL is not certified.

## Validation summary

- 354 tests collected: 322 passed, 0 failed, 32 optional PostgreSQL tests skipped because no disposable live PostgreSQL URL was configured.
- Eight V4.16.0 tests passed, including result-level extraction, estimand validation, appraisal-link validation, compatibility blockers and context-digest drift.
- SQLite fresh install, upgrade from the original V4.15.0 archive, downgrade/reupgrade and `alembic check` passed.
- The legacy evidence record was preserved with its original study-design and claim-scope values.
- SQLite `integrity_check` returned `ok`; `foreign_key_check` returned zero violations.
- Direct SQL UPDATE and DELETE attempts were rejected by database triggers on each of the three new append-only tables with persisted fixture rows.
