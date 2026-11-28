# MEDUSA V4.93.0-RI2 — Release notes

## Release identity

- Application core: `4.63.0` (historical identifier preserved).
- Biological reconstructed branch: `4.84.0-R` through `4.93.0-R`.
- Integration release: `4.93.0-RI2`.
- Integrated model engine: `1.0.0`.
- Data policy: `synthetic_only`.
- Clinical use: not authorized.

RI2 builds on the RI1-integrated source. It is a specification-led reimplementation of the documented MQC/mtUPR concepts; the original V5.14–V5.73 source archives were not available for a literal source-code port.

## What is new

1. Coupled, dimensionless MQC–mtUPR/ISR ODE model, integrated with fixed-step RK4.
2. Three experimental model-version records in the existing `ModelVersion` registry.
3. New append-only `biological_run_links` table connecting executions to model versions, Data Core variable definitions, synthetic measurements and Evidence Registry claims.
4. Linkage-manifest SHA-256 included in the immutable run digest and rechecked by the lineage endpoint.
5. Explicit measurement-to-input bindings. A measurement is consumed by the equations only when it is explicitly mapped to one of `environmental_stress`, `precursor_load` or `protein_synthesis_load`. Mapped values must be in `a.u.`/`arbitrary_unit`, finite and in `[0,1]`, and belong to a valid observed/derived record in an approved synthetic dataset. An unbound measurement is a context/provenance reference only.
6. Simulated output proxies can link to registered `VariableDefinition` entries but do not create `Measurement` rows.
7. Evidence claims are linked as context records only. The system does not promote claims, automatically adjudicate causal support or turn a model result into biological evidence.

## New API

- `GET /biology/integrated-models`
- `POST /biology/models/coupled-mqc-mtupr/simulate`
- `GET /biology/runs/{run_id}/lineage`

The previous 14 RI1 biology routes remain mounted.

## Database

Alembic head: `0041_integrated_biological_model_links`.

The migration adds `biological_run_links` and SQLite/PostgreSQL append-only triggers. Fresh SQLite upgrade, downgrade to `0040_biological_module_runs`, and re-upgrade were executed successfully. PostgreSQL server validation was not executed.

## Verification

- RI2 tests: 8 passed.
- RI1 biology regression tests: 8 passed.
- Data Core API tests: 14 passed.
- Mechanistic API tests: 5 passed.
- Mechanistic engine and verification tests: 12 passed.
- Focused test groups: 47 passed in total.
- `compileall`: passed.
- RI2 route/module verification script: passed.
- SQLite migration and downgrade/re-upgrade: passed.
- Full historical `pytest -q`: not completed within the 300-second execution limit; no full-suite pass is claimed.
- PostgreSQL live validation, performance/load testing and biological external validation: not run.

## Scientific boundaries

The model uses arbitrary, uncalibrated coefficients and aggregate proxies. It does not explicitly simulate OMA1 cleavage of DELE1, HRI/eIF2α phosphorylation, ATF4/ATF5 protein translation, named chaperones/proteases, PINK1/Parkin, ATP/ADP, oxygen-consumption rate, ROS or membrane potential. No biological dataset was used to calibrate or validate this model. Simulation output is not a biological measurement, diagnosis, prognosis or treatment recommendation.

See `docs/11_integrated_mqc_mtupr_architecture.md`, `audit/RI2_VALIDATION.md`, `INTEGRATION_MANIFEST.json` and `MANIFEST.sha256`.
