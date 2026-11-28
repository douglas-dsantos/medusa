# MEDUSA V3.2.3 release validation

## Scope

Validation Lab release for synthetic-data research prototypes. No clinical use or real patient data.

## Automated checks executed

- **50 automated tests passed** with pytest on the release source tree.
- Python source compilation completed with `python -m compileall -q src`.
- Unit tests for regression metrics and binary classification metrics.
- Cluster-bootstrap confidence interval determinism.
- Calibration and decision-curve output tests.
- Prediction interval and descriptive subgroup tests.
- Validation protocol and API permission tests.
- Group leakage and sample/preprocessing checks.
- External dataset separation check.
- Insufficient-sample status check.
- Fresh SQLite Alembic migration from an empty database.
- Upgrade of an existing V3.2.2 schema to V3.2.3 without dropping the V3.2.2 tables.
- Both SQLite databases reached Alembic revision `0003_validation_lab` and contained 22 application tables, 12 seeded mechanisms, and 7 seeded evidence sources.
- Direct SQLite SQL checks confirmed that UPDATE and DELETE operations are blocked for `validation_protocols`, `validation_runs`, and `validation_run_events` by append-only triggers.

## Environment checks and limitations

- A `pip check` in the shared development environment reports an unrelated pre-existing environment conflict: `moviepy 2.2.1` requires `pillow<12`, while the shared environment has Pillow 12.3.0. This is not a MEDUSA dependency edge and does not affect the pytest run or Python source compilation.
- PostgreSQL migration and trigger execution were **not** tested against a live PostgreSQL server in this environment. The PostgreSQL path remains a required staging check.
- The test SQLite fixture enables foreign-key enforcement during API tests; it disables the pragma only during teardown so SQLAlchemy can drop dependent test tables.

## Explicitly not validated in this release

- PostgreSQL migration and trigger execution against a live PostgreSQL server.
- Temporal holdout, nested cross-validation, survival, multiclass, repeated-measures, and federated validation.
- Clinical validity, fairness, safety, or clinical utility for any biomedical model.
- Complete absence of data leakage; automated checks are limited to the declared metadata.
- Formal sample-size adequacy; protocol minima are investigator-declared operational thresholds.
- Compliance of a manuscript with the complete TRIPOD+AI checklist or a formal PROBAST+AI assessment; MEDUSA only provides fields and workflow support.

## Release gate

A validation run with `run_status=completed` means the requested calculations completed and declared automated checks passed. It does not confer a validated model status, clinical readiness, scientific truth, or regulatory approval.
