# MEDUSA V3.3.2 — Release Validation

## Release scope

V3.3.2 adds a longitudinal visit registry, missingness records, measurement method versioning, replicate metadata, explicit longitudinal estimands, optional Gaussian mixed-effects models, descriptive OLS diagnostics, and a deterministic synthetic simulation suite.

## Automated validation in the build environment

- Python compilation: `python -m compileall -q src tests alembic` passed.
- Automated tests: 95 tests passed in the local build environment.
- Fresh SQLite migration: `0001_initial_data_core` through `0006_longitudinal_visit_registry` passed.
- Upgrade test: a copy of the V3.3.1 SQLite database at Alembic revision `0005_longitudinal_engine` upgraded to `0006_longitudinal_visit_registry`.
- Preserved report count: the upgrade test retained all 7 existing intelligence reports.
- New schema checks: `study_visits`, `missingness_records`, `visit_id`, `replicate_group_id`, `replicate_type`, visit windows, and measurement method version were present after migration.
- SQLite database triggers were present for append-only measurements, measurement methods, missingness records, and intelligence reports in the migration test.
- API integration tests cover visit creation/status transition, missingness recording, visit-linked measurement validation, method-version provenance, and longitudinal report context.
- Synthetic simulation script completed with fixed seed `2026`, 200 repetitions, and 60 synthetic participants per repetition.

## Mixed-effects implementation check

The build environment had `statsmodels 0.14.6`. The automated mixed-effects test used the random-intercept structure and completed with a finite time coefficient. The random-intercept-plus-slope structure remains more sensitive to identifiability and optimizer convergence; when convergence fails the report suppresses the coefficient and records the non-convergence status.

## Not verified

- Live PostgreSQL migration, foreign-key, and trigger behavior was not tested because no PostgreSQL service was available in the build environment.
- No load, concurrency, or performance benchmark was run.
- No independent statistician review, external cohort replication, or biological validation was performed.
- No real human or animal data were used.
- No diagnostic/prognostic/therapeutic or clinical workflow validation was performed.

## Release decision

The code is suitable as a local, synthetic-data research software prototype for continued engineering and statistical review. It is not a validated biomedical model or a clinical system. PostgreSQL live verification and an independent statistical review are required before treating the new components as deployment-ready.
