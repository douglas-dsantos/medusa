# MEDUSA V4.96.0-RI7 Patch Notes

Extends `MEDUSA_RI4` (`4.95.0-RI6`) with structural identifiability/sensitivity diagnostics for the coupled MQC-mtUPR-ISR ODE model, empirical `GSE134986` cross-quantification & knockdown QC concordance, and live PostgreSQL 16.16 Alembic/trigger verification.

## Modified & Added Files

- `src/medusa/biology/integrated/identifiability.py` (sensitivity Jacobian, SVD FIM rank/nullspace comparison across `OBSERVATION_LAYERS`, deterministic `evaluate_sensitivity_envelope`)
- `src/medusa/biology/integrated_api.py` (`POST /biology/models/coupled-mqc-mtupr/identifiability-audit`, `POST /biology/models/coupled-mqc-mtupr/sensitivity-envelope`, updated `GET /biology/integrated-models` metadata)
- `scripts/gse134986/audit_concordance.py`, `scripts/gse134986/workflow.py` (`audit-concordance` subcommand and optional `dossier` linkage)
- `tests/test_identifiability_and_concordance_ri7.py`, `tests/test_coupled_perturbation_probe_ri6.py`, `tests/test_gse134986_ri4_workflow.py`, `tests/test_postgres_head_optional.py`
- `docs/220_identifiability_concordance_and_postgres_ri7.md`

## Reproducible Verification Commands

```bash
python scripts/gse134986/workflow.py --workdir data/GSE134986 audit-concordance
python scripts/gse134986/workflow.py --workdir data/GSE134986 dossier
pytest -o addopts="" -v --tb=short tests/test_identifiability_and_concordance_ri7.py tests/test_gse134986_ri4_workflow.py tests/test_coupled_perturbation_probe_ri6.py tests/test_biology_integrated_models_ri2.py
```

