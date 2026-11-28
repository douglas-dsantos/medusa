# MEDUSA V4.25.0 — Validation Report

## Release scope

Dependence-Aware Inference & Covariance Uncertainty Foundation. Validation uses synthetic data only.

## New tests

- Domain validation, deterministic seeds, bounded simulation budget.
- Correctly specified and misspecified working covariance recording.
- Balanced and unbalanced clusters.
- Normal and Student-t study/sampling distributions.
- CR0 and CR1-G operating-characteristic outputs.
- CR2 scalar Satterthwaite known-answer fixture.
- Statsmodels CR0 independent reference cross-check.
- API authorization, persistence, digest retrieval, invalid inputs and duplicate IDs.

## Known-answer CR2 fixture

For four clusters containing one equally weighted observation each, the CR2 correction reduces to the sample variance divided by the number of clusters, and the scalar Satterthwaite df is `G-1`. The implementation test checks this identity to tight floating-point tolerance. A second unequal-weight, six-cluster fixture currently yields a weighted intercept of `0.8121959028442417`, CR2 variance `0.012139818860157739`, and Satterthwaite df `4.8872994667867875`. These are MEDUSA regression-fixture values, not an independent R-package result.

## Independent implementation checks

- CR0 comparison: Statsmodels `WLS` + `cov_cluster(use_correction=False)`. The release environment comparison must be reported with the actual installed version and absolute difference.
- CR2: R `clubSandwich` comparison is documented with a fixed fixture and script, but not executed in this environment because `Rscript` is unavailable. CR2 remains experimental; algebraic fixture tests are not a substitute for an independent package comparison.

## Database/API validation

Migration `0036_dependence_aware_inference` creates a new append-only benchmark table. Validation includes fresh SQLite upgrade, `alembic check`, downgrade and re-upgrade, integrity and foreign-key checks, API persistence/retrieval and direct UPDATE/DELETE trigger probes.

## Explicit non-claims

- No live PostgreSQL validation unless a test server is configured and exercised.
- No validation of moderators, multiple contrasts, multivariate hypothesis tests or general `rma.mv`-style models.
- No claim that CR2 is interchangeable with all `clubSandwich`/`metafor` CR2 configurations.
- No production evidence pooling, no clinical data, no biological inference.

## Included 1,000-replication demonstration

Scenario: 12 independent study clusters, up to 3 effects per cluster, unbalanced cluster sizes, true within-cluster sampling correlation 0.60, working correlation 0.10, true and working tau-squared 0.25, Student-t sampling errors with 5 df, seed `20261107`. All methods had 1,000 valid replications. Empirical 95% coverage was 0.922 for the working-model interval, 0.939 for CR0, 0.946 for CR1-G and 0.946 for CR2-Satterthwaite. The CR2 mean df was 10.63 (minimum 9.98). Coverage Monte Carlo SE for 0.946 was 0.00715. This single designed scenario is illustrative only; it does not establish method superiority or external calibration. Exact output is in `results/dependence_inference_demo_v425.json`.

## Release regression and platform checks

- Historical regression: **514 collected, 476 passed, 38 skipped, 0 failed**, run in five bounded groups across 64 test modules.
- Focused V4.25/domain/API and adjacent synthesis checks: **94 passed** before the final additional fixed CR2 fixture; the final full grouped suite includes that fixture.
- `compileall` passed for `src`, `tests` and `alembic`.
- API import reports version `4.25.0`; both V4.25 endpoints are registered.
- CR0 fixed-fixture cross-check against Statsmodels 0.14.6 passed; absolute variance difference `8.673617379884158e-18` (tolerance `1e-10`).
- SQLite migration `0036_dependence_aware_inference`: fresh upgrade, `alembic check`, downgrade to `0035` and re-upgrade passed. `PRAGMA integrity_check` returned `ok`; `PRAGMA foreign_key_check` returned no rows.
- SQLite append-only probes: both direct `UPDATE` and `DELETE` were rejected by database triggers; the benchmark row remained unchanged.
- 38 skipped tests are optional PostgreSQL checks because `MEDUSA_TEST_POSTGRES_URL` was not configured. PostgreSQL live validation is outstanding.
- R/`clubSandwich` CR2 cross-package execution was not run because `Rscript` was unavailable. The fixed analytic CR2 fixtures passed, but external CR2 validation remains outstanding.
