# MEDUSA V4.40.0 — Validation Record

- Base release: V4.39.0.
- Application version: 4.40.0.
- Database schema head: `0039_profile_likelihood_diagnostics` (unchanged).
- Public API routes: unchanged.
- Data scope: synthetic only.

## Selected validation

Focused V4.40 tests cover:

- Campaign extension cap checks, checkpoint/report identity, and deterministic seed/replication preservation.
- Append-only hash-chain verification and tamper detection.
- Multiple extensions on one campaign.
- Resume of an extended campaign using the stored precision context.
- Paired fixed-horizon CRPS and interval-width comparisons.
- Bonferroni adjustment and explicit margin handling.
- Suppression of inferential labels for incomplete campaigns or fit failures.
- Inner CRPS MCSE contribution reporting without assuming zero covariance across methods.
- Resource ledger hash-chain and process-lifetime RSS semantics.

The selected suites passed in three groups: 37 tests (V4.37–V4.40 campaign, precision, sharding and design), 38 tests (V4.33–V4.36 predictive methods), and 39 tests (API/data-core/operations compatibility), for **114 passed**. Python compilation passed. A fresh SQLite upgrade reached `0039_profile_likelihood_diagnostics`; `alembic check` found no new operations, `PRAGMA integrity_check` returned `ok`, and `PRAGMA foreign_key_check` returned no rows. Details are in `results/release_validation_summary_v440.json`.

### Integrated synthetic smoke

A real engine run executed one three-study balanced synthetic scenario with ten outer replications, extended it to twenty, and resumed the same deterministic campaign. All 20 outer replications were valid, with zero fit failures. Ten predictive methods generated forecasts; the paired comparison command produced 18 CRPS/interval-width comparisons against PCD-full. No superiority or non-inferiority margin was supplied, so no winner was declared. The campaign reached its 20-replication cap but **did not** reach the conservative Monte Carlo precision target. The run is recorded in `results/v440_integrated_smoke_summary.json`.

## Limitations

- R/Rscript is unavailable; no `seqcomp`, `pimeta`, `cdmeta`, or `metafor` execution is claimed.
- No live PostgreSQL server was available.
- The complete historical test suite was not executed as one run.
- The example paired-comparison margins are illustrative, not scientifically prescribed.
- Student-t intervals for CRPS/width are fixed-horizon approximations under independent outer replications and finite-variance paired differences; no sequential validity is claimed.
- Resource high-water RSS is process-lifetime and not shard-exclusive.
- Hash chains detect edits but are not digital signatures.
