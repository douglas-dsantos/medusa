# MEDUSA V4.93.0-RI2 — validation report

## Scope

RI2 adds a specification-led integrated MQC–mtUPR/ISR research model, model-version registration, and typed append-only links to Data Core measurements/variables and Evidence Registry claims.

## Executed checks

| Check | Result | Notes |
|---|---|---|
| `compileall` for source/tests/scripts | Passed | Executed after implementation |
| RI2-focused tests | 8/8 passed | Catalog, simulation, bounds, Data Core links, Evidence Registry links, append-only ORM behavior |
| RI1 biology integration tests | 8/8 passed | Existing biology routes and records |
| Data Core API tests | 14/14 passed | Measurements, lineage, dataset scope, visits and variable/method contracts |
| Mechanistic API tests | 5/5 passed | Existing mechanistic endpoints |
| Mechanistic engine + verification tests | 12/12 passed | Existing ODE and verification behavior |
| SQLite fresh migration | Passed | Alembic reached `0041_integrated_biological_model_links` |
| SQLite migration downgrade/re-upgrade | Passed | Downgraded to `0040_biological_module_runs`, then upgraded to `0041` |
| SQLite link table triggers | Passed | Direct SQL UPDATE and DELETE both raised `biological_run_links is append-only`; row remained present |
| Measurement binding contract | Passed | Bound synthetic values are applied only to declared normalized input targets; unbound values remain context-only; out-of-range values are rejected |
| Distribution reproducibility | Passed | SHA-256 sidecars, 787 source-manifest entries, ZIP CRC, and applying the RI2 patch to a clean RI1 source matched the RI2 source tree |
| Full `pytest -q` | Not completed | Exceeded the 300-second execution limit; no full-suite pass is claimed |
| `test_research_reproducibility.py` | Not completed | Exceeded the 300-second execution limit in this environment |
| PostgreSQL live migration | Not run | Requires a PostgreSQL service and deployment-like configuration |
| Biological calibration/external validation | Not run | No experimental MQC/mtUPR dataset was ingested/calibrated |

## Focused automated test total

The completed focused groups above represent 47 passing tests (8 + 8 + 14 + 5 + 12). These are selected unit/API compatibility groups, not the full historical test suite.

## Migration behavior

The new Alembic revision is `0041_integrated_biological_model_links`, immediately after `0040_biological_module_runs`. It creates `biological_run_links` and installs SQLite/PostgreSQL append-only triggers using the project's existing PostgreSQL trigger function.

## Data and evidence lineage

- Model outputs may be linked to registered Data Core `VariableDefinition` entries, but RI2 does not create a `Measurement` from a simulation output.
- Input measurement links are restricted to valid observed/derived measurements in an approved synthetic dataset. Only explicit mappings to `environmental_stress`, `precursor_load` or `protein_synthesis_load` affect the equations; mapped values must use `a.u.`/`arbitrary_unit` and lie in `[0,1]`. Unmapped links are provenance/context references only.
- Evidence claims are linked as background, methodological, context-supporting or context-contradicting records. No automated evidence promotion or causal adjudication occurs.
- The run digest includes a SHA-256 digest of the semantic link manifest.

## Scientific limitations

The coupled model is dimensionless and uses synthetic/default coefficients. It has no parameter calibration, structural/practical identifiability study for this specific model, adaptive solver, stiffness detection, independent biological validation or clinical validation. Aggregate states are proxies, not direct molecular measurements.

## Source fidelity

The original V5 source archives were not present in the active Library/runtime. RI2 therefore reimplements the documented MQC/mtUPR concepts from the prior release descriptions and the current RI1 application contracts. It must not be described as a literal import of the original V5.14–V5.73 implementation.
