# V4.15.0 release validation

## Scope

Study-design-specific appraisal profiles, external framework reference capture, immutable appraisal inputs, reviewer divergence reports, and sensitivity scenario counts.

## Automated test results

- 342 tests collected.
- 314 passed.
- 28 optional PostgreSQL integration tests skipped because `MEDUSA_TEST_POSTGRES_URL` was not configured.
- 0 failed.
- The seven V4.15.0-specific tests passed.

The test suite was run in six bounded groups to avoid a single long-running process exceeding the execution limit.

## Migration validation

- Alembic revision: `0028_study_design_specific_appraisal`.
- Fresh SQLite upgrade: passed.
- Upgrade from the original V4.14.0 package, with a pre-existing evidence record: passed; record preserved.
- Downgrade and re-upgrade on a disposable database: passed.
- `alembic check`: no pending operations.
- SQLite `integrity_check`: `ok`.
- SQLite foreign-key check: zero violations.
- Direct SQL `UPDATE` and `DELETE` attempts against all three new append-only tables were blocked by triggers using persisted test rows.

## Scientific constraints

- STROBE, ARRIVE 2.0 and PRISMA 2020 profiles record reporting completeness; they are not risk-of-bias instruments.
- RoB 2 and ROBINS-I V2 use external-tool capture only. The application does not copy or reproduce external signalling questions or judgement algorithms.
- ROBINS-I V2 dated 20 November 2025 is identified as a draft subject to change.
- No automatic consensus, composite quality score, evidence-certainty grade, meta-analysis or causal inference is generated.
- Sensitivity scenarios only recode `unclear` and `not_assessed`; they do not state observed truth.
- Software tests use synthetic fixtures and do not establish biological truth or reviewer competence.

## Operational limitations

- PostgreSQL live schema, trigger and multiworker tests were not executed; 28 optional tests were skipped without a configured server.
- External frameworks remain separately maintained; the exact tool version and variant used must be entered by the reviewer.
