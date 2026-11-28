# MEDUSA V4.42.0 — Validation record

## Scope

This record reports focused software tests and a deterministic Monte Carlo null stress pilot. It is not external software validation or a publication-quality calibration study.

## Software tests

- New Catoni/p-Catoni module tests: 11 passed.
- Predictive method regression tests from V4.33–V4.41: recorded in release manifest by group.
- API/Data Core/operations compatibility tests: recorded in release manifest by group.
- Python compilation: passed.
- SQLite fresh upgrade to Alembic head `0039_profile_likelihood_diagnostics`: passed.
- `alembic check`: no new operations.
- SQLite integrity: `ok`.
- SQLite foreign-key check: zero violations.
- PostgreSQL live checks: not run (no configured live server).
- R/seqcomp reference execution: not run (`Rscript` unavailable).

## Null false-superiority stress pilot

Seed 20261112; 250 streams per scenario; maximum stream length 200; monitored prefixes 20, 50, 100 and 200; per-stream alpha 0.05. All scenarios have mean paired improvement zero and use analytically predeclared moment bounds.

| Scenario | Moment | Bound | False directional signals | Rate | Wilson 95% interval |
|---|---:|---:|---:|---:|---:|
| Normal, variance 1 | p=2 | 1.05 | 4/250 | 1.6% | 0.62%–4.04% |
| Student-t(3), variance 1 | p=2 | 1.05 | 3/250 | 1.2% | 0.41%–3.47% |
| 95% N(0,1) + 5% N(0,16) | p=2 | 1.85 | 2/250 | 0.8% | 0.22%–2.87% |
| Student-t(1.6) | p=1.3 | 4.00833 | 0/250 | 0.0% | 0.00%–1.51% |

The pilot inspected only the listed prefixes, not every integer time. It is a finite Monte Carlo diagnostic; it does not prove the theorem. The analytic confidence-sequence guarantee, when applicable, follows from the predeclared conditional-moment bound and predictable tuning assumptions.

Full machine-readable output: `results/v442_false_superiority_stress_pilot.json`.

## Limitations and pending validation

- The common moment-bound field in the checkpoint comparator must genuinely cover every endpoint; MEDUSA cannot verify this scientifically from observed outcomes.
- A too-small moment bound invalidates the guarantee.
- The synthetic null streams are generic score-difference distributions, not outputs from actual predictive forecasting methods.
- Sparse evaluation grids report only selected confidence-sequence prefixes.
- No external R implementation was run; no numerical agreement with `seqcomp` is claimed.
- No live PostgreSQL validation was run.
- The complete historical test suite was not run as one process.
- No database migration or public API route change.
- Synthetic-only; clinical use and production pooling unauthorized.
