# MEDUSA V4.37.0 — Validation report

## Functional pilot

Configuration: `examples/v437_design_variable_pilot.json`.

- Scenarios: K=3 and K=5, both using mixed total sample sizes 50/100/500.
- True tau-squared: 0.2.
- Random-effects DGP: normal.
- Outer replications: 10 per scenario.
- Methods: 10.
- Predictive draws: 1,000 for PCD methods; Nagashima bootstrap draws: 1,000.
- Valid synthetic datasets: 20/20.
- Failures: 0.
- Checkpoint state: `complete`.

This is a functional pilot only. Ten outer datasets per scenario cannot establish nominal coverage, method superiority, stable CRPS differences or PIT uniformity.

## Synthetic reference fixture

- Five studies; mixed total N: 50/100/500/50/100; equal arm allocation.
- Population variance: 10 in both arms.
- True tau-squared: 0.2; normal random effects.
- Seed: 20261117.
- Files: `examples/v437_reference_fixture.csv` and `results/v437_python_reference_fixture.json`.

The external runner covers `pimeta` (NNF/HTS/HK), `cdmeta` (related confidence-distribution comparator) and `metafor` (REML/HKSJ Riley). It checks the shared fixture and only applies direct endpoint tolerances to method pairs that are algorithmically comparable. It was not executed because `Rscript` is unavailable; no external numerical agreement is claimed.

## Automated tests

Selected combined regression command: **86 tests passed** across the new V4.37 design/generator/checkpoint/reference adapter, V4.33–V4.36 predictive regressions, and selected application compatibility/version tests. This was a selected test set, not the full historical suite.

`python -m compileall -q src tests scripts` passed.

## Database and packaging validation

- Fresh SQLite migration to the existing Alembic head `0039_profile_likelihood_diagnostics`.
- `alembic check`: no new upgrade operations.
- SQLite integrity check: `ok`.
- SQLite foreign-key check: no violations.
- Release manifest hashes and ZIP integrity verified.

No database migration or public API endpoint was added. PostgreSQL live validation was not run.

## External tools and restrictions

`Rscript` was not installed, so R package versions and cross-package numerical agreement are not available. The external adapter is prepared, not externally validated. `synthetic_only=true`, `clinical_use_authorized=false`, `production_pooling_authorized=false`. No patient data or observed clinical evidence are used.
