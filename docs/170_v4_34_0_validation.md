# MEDUSA V4.34.0 — Validation Record

## Release metadata

- Application version: `4.34.0`.
- Base version: `4.33.0`.
- Alembic head: `0039_profile_likelihood_diagnostics`.
- DB schema changes: none.
- Public API additions: none.
- Synthetic-only: true; clinical use and production pooling remain unauthorized.

## Predictive pilot

- Scenarios: 8 (3 studies; `tau_squared` = 0 and 0.2; normal, skew-normal, uniform and bimodal random-effects distributions).
- Outer synthetic data sets: 10 per scenario; 80 completed, 80 valid, 0 failures.
- Internal draws: 1,000 for PCD and 1,000 for Nagashima per outer data set.
- Confidence levels: 90% and 95%.
- Seed: `20261114`.
- Result: `results/v434_predictive_validation_pilot.json`.
- Status: functional numerical pilot only. Ten outer repetitions do not validate nominal coverage; no superiority claim is made. The zero-heterogeneity scenarios also have a degenerate future-effect distribution, so coverage is an indicator at `true_mu`, not a smooth probability curve.

## Tests and technical checks

Focused test modules executed:

- `tests/test_synthesis_predictive_bootstrap_v434.py` — new Nagashima, generalized-Q, comparators, misspecification and checkpoint tests.
- `tests/test_synthesis_predictive_edgington_v433.py` — regression tests for the preceding PCD module.
- Compatibility modules for API version reporting and operations observability/capacity/SLOs.

The focused set totalled **77 passed tests**: 12 new V4.34 statistical tests, 3 external-reference comparator tests, 8 V4.33 predictive regression tests, 13 V4.31/V4.32/V4.28 statistical regression tests, 39 compatibility tests and 2 selected profile-API authorization/schema tests. A full invocation of the five-test profile-likelihood API module exceeded the runtime limit; it is not counted as passed. The full historical suite was not run. Exact modules and counts are recorded in `results/release_validation_summary_v434.json`.

Python compilation was executed for `src`, `tests`, Alembic and scripts. A fresh SQLite database was upgraded to the existing Alembic head; `alembic check` reported no new operations; SQLite integrity and foreign-key checks were performed. No migration was added.

## External validation status

The R reference runner and fixture are included. Live comparison was **not** executed because `R` and `Rscript` are not available in the release environment. Therefore no equivalence with `pimeta` or `edgemeta` is claimed. Live PostgreSQL validation was also not executed.

## Numerical and scientific limitations

- Generalized-Q CDF uses numerical quadrature/Imhof inversion; the routine returns quadrature-error estimates and fails rather than silently accepting an integration error above its guard.
- Tau-squared confidence-distribution inversion uses finite adaptive-grid/PCHIP interpolation.
- The validation campaign preserves raw conditional coverage/width values in JSON; checkpoint file size therefore grows with replications and method count.
- Non-normal random-effects scenarios deliberately violate the normal random-effects working model. They are stress tests only.
- Known within-study variances, independent one-effect-per-study design and normal within-study sampling errors remain required assumptions.
