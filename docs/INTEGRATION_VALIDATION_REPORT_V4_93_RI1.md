# Validation report — V4.93.0-RI1

## Delivered

The ten reconstructed V4.84-R–V4.93-R biology modules are mounted under the existing V4.63 application through an authenticated `/biology` API namespace. Execution results are stored append-only in `biological_module_runs`, linked to `audit_events`, and protected by canonical JSON SHA-256 digests.

## Completed verification

- 8/8 tests in `tests/test_biology_integration_v493_ri1.py` passed.
- Python `compileall` passed for `src`, `tests`, `examples`, and `scripts`.
- Integration verification script returned `passed: true` for 10 modules, 14 required routes, persistence model registration, migration presence, preservation of core version `4.63.0`, and `synthetic_only` data scope.
- SQLite Alembic upgrade reached `0040_biological_module_runs`.
- The migration created `biological_module_runs`, plus SQLite triggers blocking UPDATE and DELETE.
- Direct SQL UPDATE and DELETE attempts were both rejected by the triggers.
- Downgrade to `0039_profile_likelihood_diagnostics` removed the new table; re-upgrade recreated it and returned to the expected head.
- Selected legacy regression files completed: `test_data_core_api.py` (14), `test_authentication.py` (1), `test_predictive_sequential_gate_v463.py` (4), `test_predictive_missingness_v462.py` (4), and `test_predictive_aci_v461.py` (3), totaling 26 passed.

## Incomplete validation

- The full pytest suite did not finish within the 300-second execution limit. It must not be described as fully passing.
- A combined selected regression run that included heavier statistical files also exceeded the execution limit. The individually completed files above are the only legacy regression totals claimed.
- PostgreSQL migration/trigger execution was not performed against a live PostgreSQL instance.
- No performance/load, penetration, multi-worker, or deployment testing was performed.
- No biological dataset calibration, experimental replication, tissue validation, or clinical validation was performed.

## Compatibility and versioning

- Historical core version remains `4.63.0` to avoid rewriting its release identity and historical telemetry.
- Integration namespace version is `4.93.0-RI1`.
- The ten V4.84-R–V4.93-R biology modules are reconstructions, not recovered historical implementation files.
- V5.14–V5.73 MQC/mtUPR/transcriptomics extensions were not available as source archives in this runtime and are not claimed as merged into this API release.

## Scientific restrictions

The new endpoints accept only `synthetic_only`. Results are exploratory software outputs, not validated biological measurements, causal proof, rejuvenation claims, diagnosis, prognosis, treatment advice, or clinical decision support.
