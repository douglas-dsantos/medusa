# MEDUSA V4.28.0 — Validation report

## Focused tests

- Profile-likelihood domain/API tests: 7 passed, 0 failed.
- Domain tests cover the pinned synthetic fixture, interval ordering, profile curves, boundary warnings, configuration validation and restricted synthetic-only scope.
- API tests cover immutable persistence/retrieval, digest verification, role restrictions, unexpected fields and invalid confidence levels.

## Grouped historical regression

- 70 test modules were completed in bounded groups to stay within execution limits.
- 560 tests collected: 522 passed, 38 skipped, 0 failed.
- The 38 skips are optional PostgreSQL tests because `MEDUSA_TEST_POSTGRES_URL` was not configured.
- This is a grouped regression result, not one uninterrupted `pytest` process.

## Numerical checks

- The nested profile maximum reproduced the V4.27 single-start REML log-likelihood to within `1e-6` on the pinned 24-study / 72-effect fixture.
- Profile-likelihood intervals were produced for `tau_squared` and `rho` using the asymptotic chi-square(1) likelihood-ratio cutoff.
- The reported estimates were approximately `tau_squared = 0.345133` and `rho = 0.426563`.
- The 95% intervals were approximately `tau_squared: 0.151766–0.779448` and `rho: 0.082219–0.626116`.
- Dense-matrix REML reference from V4.27 remains available as a separate mathematical identity check.

## SQLite migration

Migration `0039_profile_likelihood_diagnostics` was tested on a fresh SQLite database:

- Upgrade through head: passed.
- `alembic check`: no pending schema operations.
- Downgrade to `0038` and re-upgrade to `0039`: passed.
- `PRAGMA integrity_check`: `ok`.
- `PRAGMA foreign_key_check`: no rows.
- Append-only UPDATE and DELETE guards: verified.

## Package and code checks

- `compileall`: passed.
- API import and route registration: passed.
- Focused V4.28 API roundtrip with the local SQLite test client: passed.
- ZIP integrity and SHA-256 manifest verification: recorded in the release manifest.

## Outstanding validation

- The `metafor 5.2-1` external R script and profile-curve comparison were not executed because R/Rscript was unavailable in the release environment. External package equivalence remains unverified.
- No PostgreSQL server was configured; live PostgreSQL migration, transaction, trigger and concurrency validation remain outstanding.
- No Monte Carlo study of coverage for profile-likelihood intervals is included in this release. The chi-square(1) calibration is asymptotic and may be unreliable near variance-component boundaries or with few independent studies.
- The 2D likelihood surface is a coarse diagnostic grid, not a formal identifiability test.

## Scope

All records and examples are synthetic. No clinical data, production pooling, diagnosis, prognosis, treatment or clinical decision support is authorized. Mathematical verification is not biological validation.
