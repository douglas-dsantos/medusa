# MEDUSA V4.24.0 — Validation Report

## Focused tests

- 27 V4.24.0 domain and API tests passed.
- The grouped full regression collected 485 tests across 61 modules: **448 passed, 37 skipped, 0 failed** across five complete grouped pytest invocations.
- The 37 skipped cases are optional PostgreSQL tests. They were skipped because no live PostgreSQL test server was configured.
- The grouped full regression collected 485 tests across 61 modules: **448 passed, 37 skipped, 0 failed** across five complete grouped pytest invocations.
- The 37 skipped cases are optional PostgreSQL tests. They were skipped because no live PostgreSQL test server was configured.
- Coverage includes deterministic seed reproducibility, independent Gaussian identity, two-arm shared-control covariance, skew-normal and Student-t stress scenarios, contaminated-normal scenarios, invalid configuration rejection, GLS cross-implementation verification, API persistence/retrieval, digest verification, duplicate IDs and rejected top-level fields.
- The fixed GLS fixture matched Statsmodels 0.14.6 with absolute estimate and known-scale standard-error differences below `1e-10`.

## Runtime and database checks

- Python `compileall`: passed.
- API import: passed; `app.version == 4.24.0`.
- Both robustness-benchmark routes registered.
- Fresh SQLite database upgraded through `0035_dependence_aware_robustness`.
- Downgrade to `0034` and re-upgrade to `0035`: passed.
- `alembic check`: no pending schema operations.
- SQLite `integrity_check`: `ok`; `foreign_key_check`: no violations.
- Attempts to UPDATE and DELETE a test benchmark record were blocked by append-only triggers; the row remained present.
- PostgreSQL live validation: not performed because no PostgreSQL test server was configured.

## Demonstration scenario

`results/robustness_benchmark_demo_v424.json` records a deterministic synthetic shared-control scenario with non-normal true effects, Student-t sampling errors, eight studies, two contrasts per study, correlation `0.5`, 1,000 replications and seed `20261107`.

The demonstration is conditional on a known covariance matrix and known true heterogeneity. GLS is therefore an oracle benchmark. Its results must not be interpreted as the performance of a production estimator when covariance and heterogeneity must be estimated.

## Interpretation boundary

The comparator deliberately contrasts an estimator that ignores covariance with GLS supplied the full covariance. No automatic pooling or dependence adjustment has been enabled in the production synthesis workflow. The simulation does not validate biological mechanisms, clinical effects, causality, treatment, or rejuvenation.
