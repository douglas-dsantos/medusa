# V4.31.0 validation record

## Focused checks

- Interval-coverage domain tests: 4 passed, including a numerical cross-check of the fast fixed-rho REML optimizer against the existing scalar REML reference (absolute tau-squared difference below 1e-6; log-likelihood difference below 1e-9).
- Profile-likelihood domain regression tests: 4 passed.
- Profile-likelihood API suite, including optional V4.31 coverage persistence/retrieval: 4 passed.
- Application-version and operations compatibility group: 39 passed.
- Total focused tests: 51 passed across grouped execution.
- Python compilation: passed for the new coverage engine and profile-likelihood integration.

## Pilot execution

The deterministic pilot in `results/v431_interval_coverage_pilot.json` completed 4 scenarios (3 and 10 studies; true `tau_squared` 0.0 and 0.2), each with 10 outer and 10 inner bootstrap replications. It produced 840 estimated model-fit units, with zero outer and inner fit failures.

An attempted wider pilot using all six study counts and additional variance settings exceeded the execution time limit of this environment. It was not recorded as completed. Therefore the retained pilot is deliberately narrower and is only a functional smoke test, not a statistical coverage validation.

## Database and release compatibility

No SQLAlchemy model or Alembic migration was added. The new report is stored in the existing immutable synthetic profile-likelihood benchmark record, preserving the existing digest and retrieval workflow. Fresh SQLite migration and `alembic check` are still required in the final package validation.

Live PostgreSQL and external `metafor 5.2-1` validation remain unexecuted. The full historical test suite was not run as a single process; final focused and compatibility test results are reported separately in the release summary.

## Safety boundary

`synthetic_only=true`, `clinical_use_authorized=false`, and `production_pooling_authorized=false` remain explicit. The coverage module accepts only a bounded simulation configuration, not an observed dataset or clinical record.
