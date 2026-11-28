# V4.26.0 validation report

## Focused and historical regression tests

- 15 domain tests in `tests/test_synthesis_multilevel_inference_v426.py`.
- 5 API tests in `tests/test_synthesis_multilevel_inference_api_v426.py`.
- Grouped historical regression across 66 modules: 534 collected, 496 passed, 38 skipped, 0 failed. All groups completed; `tests/test_validation_engine.py` was rerun by itself after the combined shell command reached its time limit at the final group.
- The 38 ignored tests are exclusively optional PostgreSQL checks; each skip reports that `MEDUSA_TEST_POSTGRES_URL` was not configured.
- Reproducibility with a fixed PCG64 seed.
- Separate results for intercept and the study-level moderator.
- Known-answer CR2 covariance and coefficient-specific Satterthwaite fixture.
- Covariance mismatch recording and positive-definiteness checks.
- Normal and variance-standardized Student-t DGP paths.
- API authorization, invalid input, duplicate ID, digest retrieval and synthetic-only contract.

## Cross-implementation status

The independently constructed dense-matrix identity fixture reproduces the production coefficients, CR2 covariance and coefficient-specific Satterthwaite degrees of freedom. Maximum absolute differences were 0 for the coefficients, `3.47e-18` for covariance and `2.22e-15` for degrees of freedom, all within `1e-10`.

The external script `scripts/validate_cr2_clubsandwich_v426.R` is pinned to R package `clubSandwich` 0.7.0 and uses `vcovCR(type="CR2", target=I)` plus `coef_test(test="Satterthwaite")`. It was not executed in the release environment because R/Rscript was unavailable. Therefore external CR2 package validation is **not passed** and remains a gate before any future promotion of the implementation.

CR0/CR1-G/CR2/CR3 comparisons inside the Monte Carlo engine are algorithmic comparisons under the declared synthetic design; they are not independent software validations.

## Database and API

Migration `0037_multilevel_dependence_inference` was tested on a fresh SQLite database, including upgrade, `alembic check`, downgrade and re-upgrade. SQLite integrity returned `ok`; foreign-key check returned no violations. Append-only UPDATE and DELETE triggers were probed and blocked mutation.

Live PostgreSQL validation was not performed because no PostgreSQL server URL was configured.

## Regression status

See `results/release_validation_summary_v426.json` for the exact grouped regression outcome. Do not interpret ignored optional PostgreSQL tests as passed tests.
