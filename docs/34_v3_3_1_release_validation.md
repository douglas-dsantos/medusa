# MEDUSA V3.3.1 — Release validation record

## Automated test record

- Python: 3.13.5
- Test command: `python -m pytest -q`
- Collected tests: 85
- Result: 85 passed
- Test groups include authentication, API contracts, Data Core, all intelligence engines, longitudinal engine, research reproducibility, and Validation Lab.

## Longitudinal engine checks

- Exact linear slope recovery from synthetic trajectories with irregular observation days.
- Participant-cluster bootstrap reproducibility with a fixed seed.
- Same-day replicate arithmetic averaging with count retention.
- UTC normalization for timezone-aware timestamps.
- Minimum distinct-timepoint gate.
- Minimum follow-up-duration gate.
- Exact unit consistency check.
- Missing variable and duplicate code rejection.
- Multiple variables with separate units.
- Missing-data policy explicitly verified (no imputation or smoothing).
- Bootstrap interval withheld below five estimable participants.
- Flat trajectory does not receive a false zero-width OLS interval.
- API report persistence, retrieval, version identification, and insufficient-sample status.

## Migration record

- Fresh SQLite database: migrated to `0005_longitudinal_engine`.
- Upgrade from a copy of a V3.3.0 SQLite database at `0004_biological_intelligence`: successful.
- `intelligence_reports` check constraint now includes `longitudinal`.
- SQLite append-only UPDATE and DELETE triggers recreated after table rebuild.
- Existing reports and tables preserved during the tested upgrade; the seven pre-existing V3.3.0 intelligence reports remained present after migration.

## Synthetic end-to-end demonstration

- 1 synthetic dataset.
- 12 synthetic subjects.
- 120 synthetic measurements.
- All eight engines executed and persisted reports.
- Longitudinal feature `SYN_TISSUE_X` produced participant-level trajectories and a participant-cluster bootstrap interval.
- Values are invented software fixtures; they are not physiological reference values or biological evidence.

## Manual database trigger check

The migrated SQLite database was inspected to confirm the two append-only triggers exist on `intelligence_reports`. Direct SQL UPDATE and DELETE attempts were executed and both aborted with the append-only trigger error. The application-level ORM protection is also covered by existing immutability tests.

## Remaining release gates

- Live PostgreSQL migration and trigger test not executed in this environment.
- No load or concurrency benchmark.
- No external scientific validation.
- No human, animal, patient, or clinical dataset validation.
- No mixed-effects or mechanistic model validation.
- No ethics/regulatory approval for clinical use.

## Conclusion

V3.3.1 is an engineering prototype for descriptive repeated-measure trajectories on approved synthetic data only. Passing software tests and SQLite migrations does not validate its method for clinical, biological-aging, or treatment-effect interpretation.
