# MEDUSA V4.33.0 — Validation Record

## 1. New module and numerical tests

New module: `src/medusa/domain/synthesis_predictive_edgington.py`.

The module adds PCD-fixed and PCD-full predictive confidence distributions for the independent one-effect-per-study normal-normal model, plus an outer simulation that summarizes the distribution of conditional prediction-interval coverage.

New test module: `tests/test_synthesis_predictive_edgington_v433.py`.

Focused checks:

- exact Edgington/Irwin–Hall CDF values against SciPy's `irwinhall` distribution for `k = 3, 4, 7, 11`;
- `k >= 12` normal-approximation branch is finite, bounded and monotone;
- generalized `Q(tau_squared)` is non-increasing and inversion respects the non-negative boundary;
- seeded predictive draws are deterministic;
- synthetic provenance and independent-study assumptions are mandatory;
- invalid inputs and compute-budget excess are rejected;
- coverage reports include distribution summaries, not only mean coverage.

Result: 8 tests passed.

## 2. Predictive-draw benchmark

A deterministic four-study synthetic fixture was evaluated with 100,000 predictive draws per PCD method, seed `20261114`.

- Runtime: 2.497 seconds in the release environment.
- Paule–Mandel `tau_squared`: 0.0266685.
- PCD-full empirical mass at zero: 0.04198.
- PCD-fixed 95% prediction interval: approximately `[-0.3480, 0.4672]`.
- PCD-full 95% prediction interval: approximately `[-0.6291, 0.7508]`.

This is a computational and deterministic fixture, not a scientific application or external replication. The wider PCD-full interval reflects propagated heterogeneity uncertainty in this fixture; interval width alone does not establish superior calibration.

## 3. Broad functional coverage pilot

`results/v433_predictive_coverage_distribution_pilot.json`

- Study counts: 3, 5, 10.
- True `tau_squared`: 0, 0.2, 1.0.
- Outer datasets per scenario: 20.
- Predictive draws per method and dataset: 2,000.
- Scenarios: 9.
- Valid outer datasets: 180/180.
- Outer failures: 0.

The pilot confirms that the methods execute and the conditional coverage distribution is captured. Its outer replication count is too small for nominal-performance conclusions.

## 4. Focused higher-replication subset

`results/v433_predictive_coverage_highrep_subset.json`

- Study counts: 3 and 5.
- True `tau_squared`: 0.2 and 1.0.
- Outer datasets per scenario: 90.
- Predictive draws per method and dataset: 2,000.
- Scenarios: 4.
- Valid outer datasets: 360/360.
- Outer failures: 0.
- Estimated predictive-draw budget units: 1,440,000 of 1,500,000.

PCD-full 95% conditional coverage summaries:

| Studies | True tau-squared | Mean | Outer MCSE | Median | 5th percentile | 95th percentile |
|---:|---:|---:|---:|---:|---:|---:|
| 3 | 0.2 | 0.946 | 0.017 | 1.000 | 0.523 | 1.000 |
| 3 | 1.0 | 0.934 | 0.017 | 1.000 | 0.555 | 1.000 |
| 5 | 0.2 | 0.942 | 0.013 | 0.999 | 0.619 | 1.000 |
| 5 | 1.0 | 0.944 | 0.013 | 0.992 | 0.731 | 1.000 |

The medians near 1 and lower 5th percentiles demonstrate strongly asymmetric conditional-coverage distributions. This is consistent with the concern raised by Mátrai et al. that a mean-only summary can hide a mixture of very high and substantially lower conditional coverages. The current sample sizes do not provide a decisive comparison or guarantee nominal mean coverage. The predictive Monte Carlo quantile error from 2,000 draws is not included in the outer MCSE.

PCD-fixed and HTS-REML `t_(k-2)` comparators are included in the full JSON files. Some scenarios show severe over- or under-coverage and substantial differences in interval width; no method is declared the winner from this pilot.

## 5. Compatibility and release checks

- New PCD/coverage module tests: 8 passed.
- Existing V4.32 domain/inference regressions: 13 passed.
- Existing compatibility group: 39 passed.
- New module compile: passed.
- CLI smoke: passed with one scenario, 10/10 valid outer datasets and no failures.
- Full source/tests/alembic/scripts compile: passed.
- Version literals and package metadata: updated to `4.33.0`.
- SQLite migration to `0039_profile_likelihood_diagnostics`: fresh upgrade passed.
- `alembic check`: no new upgrade operations.
- SQLite integrity check: `ok`.
- SQLite foreign-key check: no violations.
- Release manifest hashes and ZIP integrity: verified.

The full historical suite was not rerun. The V4.32 full API test module timed out in the previous release environment and is not claimed as fully validated here. Live PostgreSQL execution and an independent run against the R `edgemeta` package were not available in this environment.

## 6. Scientific and operational boundaries

- The new method is limited to 3–50 independent studies with one effect per study.
- Within-study variances are treated as known; in practice the supplied standard errors are estimates, so the generalized-Q confidence distribution is approximate.
- Both within-study sampling errors and true random effects are assumed normal.
- The `k >= 12` Edgington CDF uses the normal approximation in the source paper.
- The source-method assumptions are not transferable to MEDUSA's correlated/multilevel effect data.
- Synthetic provenance is caller-attested, not independently verified.
- Twenty outer repetitions (broad pilot), 90 outer repetitions (focused subset), and 2,000 predictive draws are exploratory settings, not formal coverage validation. The source paper recommends at least 100,000 predictive draws for stable quantiles.
- No observed evidence, patient data, clinical inference, or production evidence pooling is enabled.
