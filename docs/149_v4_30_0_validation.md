# V4.30.0 validation record

- Focused domain/API and application-version compatibility tests: 46 passed.
- Python `compileall` over `src`, `tests`, and `alembic`: passed.
- Fresh SQLite migration: upgraded through `0039_profile_likelihood_diagnostics`.
- `alembic check`: no new upgrade operations detected.
- SQLite `PRAGMA integrity_check`: `ok`; `PRAGMA foreign_key_check`: no violations.
- No schema migration was added.
- The opt-in LR calibration helper was executed on the pinned 24-study synthetic fixture with 20 replicates: 20 valid, 0 failures. A deterministic pilot result is retained in `results/v430_lr_null_calibration_pilot.json`.
- Live PostgreSQL and external `metafor 5.2-1` comparisons were not run. The full historical 560-test suite was not rerun for this release; the 46 focused/compatibility tests above were run.

The 20-replicate pilot is a functional smoke test only. Its empirical quantiles and rejection rates have high Monte Carlo uncertainty and must not be treated as definitive calibration evidence.
