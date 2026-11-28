# MEDUSA V4.93.0-RI2 — package validation and scope

## Release identity

- Integration release: `4.93.0-RI2`
- Historical application core: `4.63.0`
- Base integrated release: `4.93.0-RI1`
- Data scope: `synthetic_only`
- Original V5 source archives: unavailable in the active Library/runtime; this is a specification-led reimplementation, not a literal source port.

## Focused verification

- RI2 tests: 8 passed.
- RI1 biology integration tests: 8 passed.
- Data Core API tests: 14 passed.
- Mechanistic API tests: 5 passed.
- Mechanistic engine and verification tests: 12 passed.
- Focused test total: 47 passed.
- Python compileall: passed.
- `scripts/verify_biology_integration.py`: passed; all 10 reconstructed modules and the RI2 model catalog/endpoints are registered.
- SQLite Alembic fresh upgrade: reached `0041_integrated_biological_model_links`.
- SQLite downgrade to `0040_biological_module_runs` and re-upgrade: passed.
- SQLite append-only triggers: created and checked.

## Not completed / not claimed

- The complete historical pytest suite did not finish within the 300-second execution limit.
- PostgreSQL live migration/trigger test was not run.
- Load, concurrency, penetration/security, or production deployment testing was not run.
- No biological dataset was used for parameter calibration or independent validation.
- No clinical validation or authorization.

## Data lineage contract

A Data Core measurement changes a simulated input only through an explicit `measurement_bindings` mapping to one of `environmental_stress`, `precursor_load`, or `protein_synthesis_load`, with `a.u.`/`arbitrary_unit` and value in `[0,1]`, and only if the measurement is valid observed/derived data from an approved synthetic dataset. Unmapped measurement links are context/provenance references only. Simulated outputs are linked to variable definitions but never automatically inserted as measurement rows. Evidence claims are context references, not auto-adjudicated support.

## Scientific limits

The MQC–mtUPR/ISR model is an abstract, dimensionless hypothesis with fixed-step RK4 and demonstration coefficients. It omits explicit molecular substeps including OMA1-mediated DELE1 cleavage, HRI/eIF2α phosphorylation, ATF4/ATF5 translation, named chaperones/proteases, PINK1/Parkin, direct ATP/ADP, OCR, ROS and membrane-potential measurements.
