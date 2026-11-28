# V3.3.0 Release Validation Record

## Automated tests

- Total test suite: 69 passing tests.
- Added direct engine tests for all seven modules.
- Added API integration tests for registry, report creation, digest persistence, duplicate deterministic re-runs, and non-synthetic dataset rejection.
- Added ORM append-only test for intelligence reports.

## Migration verification

- Fresh SQLite migration reached `0004_biological_intelligence`.
- Upgrade from a copied V3.2.3 database at `0003_validation_lab` reached `0004_biological_intelligence` without removing the existing tables.
- SQLite triggers `trg_intelligence_reports_no_update` and `trg_intelligence_reports_no_delete` were confirmed to reject both UPDATE and DELETE statements.

## Synthetic demonstration

- Dataset: `DATASET-INTEL-SYN-001`.
- 12 synthetic subjects.
- 8 synthetic variable definitions.
- 120 synthetic measurements: age, organ, molecular, cell composition, network, and three tissue time points per subject.
- All seven engines executed successfully; seven append-only reports were stored.

## Environment

Validation performed with Python 3.13.5, FastAPI 0.128.2, SQLAlchemy 2.0.50, NumPy 2.3.5, SciPy 1.17.0, scikit-learn 1.8.0, pytest 9.0.2, and Alembic 1.18.4.

## Remaining limitations

- PostgreSQL migrations/triggers were not run against a live PostgreSQL server in this environment.
- No performance/load testing has been performed.
- Synthetic-only; no real participant, clinical, hospital, or public biological dataset.
- No trained model, biological-age clock, causal effect, clinical interpretation, or treatment recommendation is produced.
- The current cross-sectional age/network methods are not appropriate for repeated-visit inference.
