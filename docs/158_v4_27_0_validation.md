# MEDUSA V4.27.0 — Validation report

## Focused tests

- Domain tests: 14 passed.
- API tests: 5 passed.
- Total focused tests: 19 passed, 0 failed.

## Numerical verification

- Independent dense block-diagonal covariance calculation for REML log-likelihood and GLS coefficients: passed.
- Maximum absolute log-likelihood difference: `3.55e-15`.
- Maximum absolute fixed-effect difference: `3.33e-16`.
- Deterministic 72-observation fixture profile fit converged with interior `tau_squared` and `rho` estimates.
- Repeated benchmark run with the same seed and configuration: identical output.
- The `metafor 5.2-1` external R script and fixture are included but were not executed because R/Rscript is not installed. Package-level numerical equivalence is pending.

## SQLite migration

Migration `0038_variance_component_estimation` was tested on a fresh SQLite database:

- Upgrade through head: passed.
- `alembic check`: no pending schema operations.
- Downgrade to `0037` and re-upgrade to `0038`: passed.
- `PRAGMA integrity_check`: `ok`.
- `PRAGMA foreign_key_check`: no rows.
- Append-only UPDATE and DELETE guards: verified.

## Historical regression

The complete 68-module regression suite was executed in bounded groups, with the larger synthesis groups split further to respect execution limits. Final collection: **553 tests; 515 passed, 38 skipped, 0 failed**. All 38 skips are optional PostgreSQL checks because `MEDUSA_TEST_POSTGRES_URL` was not configured. The 19 focused V4.27.0 tests are included in the 553 collected tests.

## Remaining validation gates

- Execute `scripts/validate_reml_metafor_v427.R` using R and exactly `metafor 5.2-1`; compare `tau_squared`, `rho`, coefficients and REML log-likelihood to the pinned Python fixture.
- Run PostgreSQL migration/integrity/append-only tests against a configured PostgreSQL server.
- Study convergence, boundary estimates and parameter identifiability across additional Monte Carlo scenarios before considering any estimator for observed evidence.
