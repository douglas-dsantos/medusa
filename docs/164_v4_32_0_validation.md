# MEDUSA V4.32.0 — Validation Record

## Code and API checks

- Joint-nuisance bootstrap module and validation rules added.
- API persistence test verifies the benchmark response, immutable stored report, and digest on retrieval.
- Legacy V4.31 oracle-rho coverage path and V4.28 profile-likelihood tests remain in the focused regression group.
- Python compilation and package-manifest hash verification are release checks.
- Database schema is unchanged; current Alembic head remains `0039_profile_likelihood_diagnostics`.

## Focused test results

Domain and numerical tests:

- `tests/test_synthesis_joint_bootstrap_intervals_v432.py`
- `tests/test_synthesis_interval_coverage_v431.py`
- `tests/test_synthesis_profile_likelihood_v428.py`

Result: 13 passed.

API persistence integration:

- `test_profile_likelihood_api_persists_v432_joint_nuisance_bootstrap_confidence_sets`

Result: 1 passed. The complete API test module was not rerun as one group in the final pass. A broader mixed test command exceeded the execution window; no claim of full historical-suite completion is made for this release.

## Pilot experiment

Two bounded deterministic scenarios were recorded in `results/v432_joint_nuisance_bootstrap_pilot.json`:

| Scenario | Studies | True tau-squared | Outer reps | Inner reps | Estimated fit units |
|---|---:|---:|---:|---:|---:|
| Boundary | 3 | 0.0 | 10 | 10 | 530 |
| Positive variance | 5 | 0.2 | 10 | 10 | 530 |

The boundary scenario had 0 outer fit failures and 1 inner candidate/bootstrap failure; 7 of 10 unrestricted fits reached the `tau_squared=0` boundary and one reached the lower `rho` bound. The positive-variance scenario had 0 outer and 0 inner failures; one unrestricted fit reached the zero-variance boundary. All three estimators ran with `rho` estimated as a nuisance parameter. The observed coverage estimates vary substantially across methods and are extremely imprecise. For instance, the percentile interval had 0.556 coverage for the positive-variance pilot among 9 valid outer replications (MCSE 0.166); this is a warning signal for further investigation, not a stable estimate of true coverage. In the boundary case, bootstrap-LR coverage was 0.889 among 9 valid true-candidate calibrations (MCSE 0.105). These pilot rates must not be interpreted as nominal-performance estimates.

An attempted broader multi-scenario run exceeded the execution window and is not included as a completed result.

## Database and external validation status

No schema migration was created. Fresh SQLite migration and `alembic check` are release verification steps. Live PostgreSQL execution was not available. An independent comparison with `metafor 5.2-1` was not run because an R runtime/reference execution was not available in this work session.

## Non-negotiable limitations

This release is synthetic-only. Ten outer repetitions and ten inner bootstrap repetitions are functional smoke-test settings, not a method-validation campaign. They cannot demonstrate nominal 90%, 95%, or 99% coverage. The finite tau-squared grid creates grid-resolution error, and the plug-in nuisance bootstrap is not exact nuisance elimination. No production synthesis, patient-data processing, clinical inference, or clinical use is authorized.
