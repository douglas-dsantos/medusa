# MEDUSA V4.35.0 — Validation Record

## Release metadata

- Application version: `4.35.0`.
- Base version: `4.34.0`.
- Alembic head: `0039_profile_likelihood_diagnostics`.
- Database schema changes: none.
- Public API additions: none.
- Synthetic-only: true; clinical use and production pooling remain unauthorized.

## Focused completed pilot

- Scenarios: 4 (3 studies; true tau-squared 0 and 0.2; normal and standardized Student-t(3) random effects).
- Outer synthetic meta-analyses: 10 per scenario; 40 completed, 40 valid, 0 failures.
- Predictive draws per method/dataset: 1,000 for PCD and Nagashima; 1,000 for HTS and Partlett–Riley predictive samples.
- Future-effect target draws for conditional expected CRPS: 256 per meta-analysis.
- Confidence levels: 90% and 95%.
- Seed: `20261116`.
- Result: `results/v435_predictive_calibration_focused.json`.
- Status: functional pilot only. Ten meta-analyses per scenario are inadequate for nominal-coverage or method-superiority conclusions.

### Illustrative 3-study, tau-squared 0.2, Student-t(3) scenario

| Method | Mean CRPS | Outer MCSE | Paired CRPS difference vs PCD-full |
|---|---:|---:|---:|
| Nagashima | 0.3420 | 0.0363 | 0.0026 |
| PCD-full | 0.3394 | 0.0276 | 0.0000 |
| PCD-fixed | 0.3244 | 0.0264 | -0.0150 |
| HTS-DL t(K-2) | 0.3669 | 0.0495 | 0.0274 |
| Partlett–Riley/HK t(K-2) | 0.3863 | 0.0556 | 0.0468 |

This table is a 10-replication pilot with additional target-draw Monte Carlo error. The paired intervals are wide and no superiority inference is justified. PCD-fixed may show a lower CRPS in this small pilot despite ignoring uncertainty in heterogeneity; this is not evidence to prefer it.

For the same scenario, 95% mean conditional coverages ranged from 82.5% (PCD-fixed) to 99.9% (HTS). The conditional coverage distributions were highly variable. The small pilot is not a validation of the nominal 95% target.

## Interrupted multiscenario run

- Eight scenarios (3 and 5 studies; tau-squared 0 and 0.2; normal and Student-t(3)).
- 32 completed/valid replication datasets across scenarios; 0 failures.
- The run was interrupted by the execution-time limit after two complete campaign sweeps. It remains `in_progress` and is stored as `results/v435_predictive_calibration_multiscenario_partial.json`.
- This incomplete file is retained for computational profiling only and is not used as a completed validation result.

## Tests and technical checks

Grouped focused validation totalled **83 passed tests**:

- Predictive and statistical regression group: 37 passed (8 new V4.35 tests, V4.34 Nagashima tests, V4.33 PCD tests, V4.31 coverage tests and V4.32 joint-bootstrap tests).
- V4.28 profile-likelihood domain tests: 4 passed.
- Compatibility/reference group: 42 passed across Data Core API, observability, capacity, SLOs and external-reference comparator tests.
- The first combined invocation hit the execution-time limit; the same modules were rerun in smaller groups and all listed tests passed.
- The full historical suite was not run.

Python compileall was run for source, tests, Alembic and scripts. Fresh SQLite migration, Alembic schema check, SQLite integrity and foreign-key checks were run. No migration is introduced. Live PostgreSQL validation remains outstanding.

## External package validation

R/Rscript is unavailable. The `pimeta` and `edgemeta` scripts and V4.34 fixture comparators remain included, but external package execution and numerical agreement were not established in this environment.

## Important interpretation limits

- CRPS is evaluated from finite predictive samples and finite future-effect target draws. Both layers contribute Monte Carlo error.
- Paired method comparisons are against PCD-full, use unadjusted normal approximations and are descriptive.
- Coverage for non-normal DGPs measures robustness under misspecification of the normal random-effects analysis model.
- The 1,000-replication example config is included but was not run to completion.

## Methodological context

The addition of CRPS and coverage-distribution diagnostics is motivated by the 2026 simulation study in *Research Synthesis Methods* (DOI `10.1017/rsm.2025.10055`), which evaluates not only mean coverage but also median/distributional coverage, interval lengths and CRPS. The PCD method lineage is documented by Kronthaler and Held (Biometrics, 2026; DOI `10.1093/biomtc/ujag167`). These publications motivate the diagnostics; they do not validate MEDUSA's implementation or the limited pilot in this release.
