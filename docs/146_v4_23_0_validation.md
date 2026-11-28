# MEDUSA V4.23.0 — Validation Report

## Test suite

- **458 tests collected.**
- **421 passed.**
- **37 skipped.**
- **0 failed** across the completed grouped regression.
- All 59 test modules completed successfully in four grouped pytest invocations. A single full-suite invocation exceeded the environment time limit near 97%; the grouped runs completed the entire collection and are the conclusive regression result.
- **19 focused V4.23.0 tests passed**, covering configuration bounds, seed reproducibility, balanced and heterogeneous standard-error designs, zero heterogeneity, Monte Carlo metrics, independent reference checks, API creation/retrieval, digest verification, duplicate IDs and rejected request fields.

The 37 skipped cases are optional PostgreSQL tests; no live PostgreSQL URL/server was configured. They were skipped, not passed.

## Statistical reference checks

The fixed reference fixture passed all 3 checks:

| Method | Independent reference | Result |
|---|---|---|
| DerSimonian-Laird | Statsmodels 0.14.6 `combine_effects(method_re="chi2")` | Passed |
| Paule-Mandel | Statsmodels 0.14.6 `combine_effects(method_re="iterated")` | Passed |
| REML | SciPy bounded minimization of restricted log-likelihood | Passed |

This is one numerical fixture, not a broad equivalence certificate. The cross-check does not establish universal equivalence over every data configuration.

## Application and migration

- Python `compileall`: passed.
- API import: passed; application version is `4.23.0`.
- Simulation POST and GET routes: registered and exercised successfully through the API test client.
- Fresh SQLite migration: upgraded through `0034_statistical_simulation_benchmarks`.
- `alembic check`: no pending operations.
- Downgrade to `0033_synthesis_eligibility_adjudication` and re-upgrade to `0034`: passed.
- SQLite `integrity_check`: `ok`.
- SQLite `foreign_key_check`: no violations.
- Database append-only triggers: attempts to UPDATE and DELETE a benchmark row were rejected; the row remained present.
- PostgreSQL live validation: not performed.

## Example simulation

`results/simulation_benchmark_demo_v423.json` contains a deterministic 1,000-replication illustration with 8 studies, true mean 0.5, true tau-squared 0.25, heterogeneous within-study standard errors from 0.25 to 1.0 and seed 20261107. It is an example of one declared synthetic scenario, not a recommended universal configuration or evidence about biological studies.

## Final limitations

The benchmark only represents a univariate normal-normal random-effects model with known within-study variances. It does not simulate dependent effects, multi-arm/shared-control structures, missingness, selective reporting, outliers, skewed sampling errors, non-normal true effects, unit conversion or biological mechanisms. PostgreSQL remains unverified. Monte Carlo operating characteristics and agreement on a fixed independent fixture do not establish biological validity, causal evidence or clinical utility.
