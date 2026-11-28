# MEDUSA V4.39.0 — Validation Record

## Release identity

- Application version: `4.39.0`
- Base release: `4.38.0`
- Alembic head: `0039_profile_likelihood_diagnostics`
- Database schema change: none
- Public API route change: none
- Input data class: synthetic only
- Clinical use authorized: false
- Production pooling authorized: false

## Statistical tests

Ten V4.39-specific tests cover precision configuration validation, bounded empirical-Bernstein intervals, monotonic tightening, rejection of values outside `[0,1]`, planning comparison, all-endpoint precision gates, fit-failure and observation-accounting blocking, campaign resume/performance recording, shard-wide multiplicity/merge, and changed-configuration/checkpoint tampering rejection. Focused regression groups additionally cover V4.37 design generation, V4.36 predictive methods, V4.33/V4.34 PCD and bootstrap, V4.31/V4.32 interval/coverage inference, data-core API and operations compatibility.

## Focused test execution

- Group A1 (V4.39 precision and V4.37 design): 19 passed.
- Group A2 (V4.36 prediction methods and V4.33/V4.34 methods): 30 passed.
- Group A3 (data-core API and operations compatibility): 39 passed.
- Additional V4.35 predictive calibration module: 8 passed.
- Additional V4.31 interval coverage module: 4 passed.
- Additional V4.32 joint bootstrap interval module: 5 passed.
- Total selected tests passed: 105.
- A combined invocation of these modules exceeded the process time limit; the modules were rerun in smaller groups. Do not report this as a single-process full-suite run.

## Functional checks

- Python compileall: passed.
- CLI precision plan for the 72-scenario template: passed.
- Three-shard deterministic plan: passed; K partition is `[3,20]`, `[5,30]`, `[10,100]`.
- One-dataset predictive evaluation smoke test: 10 methods produced finite CRPS and finite 95% interval widths. This is a runtime check, not a method-validation study.
- Resume, checkpoint digest lock, precision setting lock, global shard multiplicity and shard merge: passed in deterministic test harnesses.

## Precision plan example

For the supplied 72-scenario template with 10 methods and one nominal level (95%), there are 720 simultaneous endpoints. With familywise alpha 0.05 and target half-width 0.05, worst-case empirical-Bernstein planning requires 8,441 outer replications per endpoint. The fixed-look normal approximation is 1,583; this is reported only as a non-sequential planning comparator. Maximum configured outer replications are 10,000, so the worst-case empirical-Bernstein plan is feasible under the cap. With 16,440 estimated draw-units per dataset, the worst-case precision plan corresponds to approximately 9.99 billion draw-units; this is a workload proxy, not measured CPU time. This sample-size calculation does not mean 8,441 replications will be required or sufficient for every realized dataset; actual stopping uses observed sample variance and the same bound.

## Database checks

- Fresh SQLite upgrade to `0039_profile_likelihood_diagnostics`: passed.
- `alembic check`: no new operations detected.
- SQLite integrity check: `ok`.
- SQLite foreign-key check: no violations.
- PostgreSQL live validation: not run; no server configured.

## External references

- R/Rscript availability: unavailable.
- External `pimeta`, `cdmeta`, `metafor` comparison: scripts inherited from V4.38 and not executed.

## Package checks

- Release manifest contains hashes for all packaged files except the manifest itself.
- ZIP integrity test: passed.
- Full historical test suite: not run.

## Interpretation

V4.39 validates its precision governance and execution orchestration under focused tests and synthetic smoke checks. It does not establish predictive-method coverage, calibration, superiority, external reproducibility, biological validity, or clinical readiness.
