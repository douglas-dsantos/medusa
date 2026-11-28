# MEDUSA V4.36.0 — Validation Report

## Release scope

- Expanded predictive method roster to ten comparators.
- Added per-target independently resampled ensemble ranks and randomized rank-PIT calibration summaries.
- Added study-count support through K = 100.
- Added resumable V4.36 campaign runner and example configurations.
- No database schema migration and no public API endpoint change.
- Synthetic-only; clinical use and production pooling remain unauthorized.

## Pilot configuration

File: `examples/v436_predictive_calibration_pilot.json`

- K = 3.
- True `tau_squared` = 0.2.
- Random-effects DGP: normal and standardized Student-t(3).
- 10 outer datasets per scenario.
- 1,000 predictive Monte Carlo draws for PCD methods and Nagashima bootstrap.
- 64 future-effect targets per outer dataset.
- 40 independently resampled ensemble members per future target for rank-PIT.
- Confidence level: 95%.
- Seed: 20261116.

## Pilot execution result

- Scenarios: 2.
- Outer meta-analysis datasets requested/completed: 20.
- Valid datasets: 20.
- Failures: 0.
- Methods per dataset: 10.
- Rank-PIT target cases: 640 per method per scenario.
- Campaign status: `complete`.

The numerical results are saved in `results/v436_predictive_calibration_pilot.json`. With only ten outer datasets per scenario, all method-specific coverage means, medians, quantiles, CRPS differences and PIT histograms are functional diagnostics, not evidence of nominal coverage or method superiority. For example, some methods showed near-unity median coverage alongside much lower lower-tail coverage in the same small pilot; that pattern is precisely why the distribution of conditional coverage is reported.

## Tests executed

Focused test commands:

```bash
PYTHONPATH=src pytest -q tests/test_synthesis_predictive_validation_v436.py
PYTHONPATH=src pytest -q tests/test_synthesis_predictive_validation_v436.py tests/test_synthesis_predictive_validation_v435.py tests/test_synthesis_predictive_bootstrap_v434.py tests/test_synthesis_predictive_edgington_v433.py
```

- V4.36 focused module: 10 passed.
- Combined V4.33–V4.36 predictive-method tests: 38 passed.
- Python compilation for the new domain module, runner and tests: passed.

The V4.35 historical test module was included in the combined run. This is not a full historical regression suite. PostgreSQL integration and independent R package checks were not run because the environment did not provide a PostgreSQL service or R/Rscript.

## Independent implementation checks still pending

- R execution against `pimeta` for Nagashima and HTS variants.
- Independent comparison against a Wang–Lee reference implementation.
- Independent comparison against `edgemeta` for the PCD comparator.
- Larger Monte Carlo replication to estimate coverage and PIT histogram uncertainty precisely.
- Exact reproduction of the published two-arm sample-size and within-study variance-generating design.

The included 1,000-replication template is not executed by this release. It is a resumable starting point; a 1,000-replication run alone is not a substitute for comparing external implementations or evaluating Monte Carlo precision.

## Scientific boundaries

The randomized rank histogram is a descriptive ensemble-calibration diagnostic. A flat histogram does not prove conditional reliability and may conceal biases or misspecified dependence. The PIT histogram is not converted into a significance test. CRPS, coverage, width and rank-PIT are distinct metrics and must be interpreted jointly.

No real clinical observations, patient data, diagnoses, prognosis, treatment support or production statistical synthesis are covered by this release.
