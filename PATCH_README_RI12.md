# PATCH README — V4.101.0-RI12

## Scope
`V4.101.0-RI12` adds:
- Leave-One-Sample-Out (LOSO) replicate dispersion leverage and multi-replicate panel concordance auditing (`POST /biology/transcriptomics/replicate-leverage`, `TXL-`, `medusa.transcriptomics.replicate_leverage_audit.v1`)
- Selection-free orthogonal-conditioning affine York (2004) EIV scaling vs. through-origin nested model comparison (`POST /biology/transcriptomics/affine-scaling`, `TXF-`, `medusa.transcriptomics.selection_free_affine_scaling_audit.v1`)
- Piecewise stress-pulse + washout-recovery 11-parameter joint identifiability & nuisance-marginalized profile frontier (`POST /biology/models/coupled-mqc-mtupr/washout-recovery-frontier`)
- Washout-recovery `H1/H2/H3` hypothesis discrimination with `mtupr_activation_rate` and `mtupr_deactivation_rate` kinetic nuisances freed (`POST /biology/models/coupled-mqc-mtupr/washout-hypothesis-discrimination`)

## Modified & Added Code
- `src/medusa/transcriptomics/attenuation.py` (`ATTENUATION_ENGINE_VERSION = "0.6.0-ri12"`)
- `src/medusa/transcriptomics/api.py`
- `src/medusa/biology/integrated/washout_recovery_design.py`
- `src/medusa/biology/integrated_api.py`
- `scripts/gse134986/evaluate_heteroscedasticity_and_model_selection.py`
- `scripts/gse134986/evaluate_heteroscedasticity_and_washout_ri12.py`
- `scripts/gse134986/workflow.py` (`heteroscedasticity-washout-audit`, `dossier`)
- `tests/test_heteroscedasticity_and_washout_ri12.py` (and `4.101.0-RI12` / `0.6.0-ri12` version alignment in `tests/test_*_ri6..ri11.py`)
- `docs/225_replicate_leverage_affine_eiv_and_washout_frontier_ri12.md`

## Schema & Immutability
- No Alembic schema changes (`0043_transcriptomics_attenuation_audits` remains head on SQLite & PostgreSQL 16.16).
- `src/medusa/biology/integrated/coupled.py`, `src/medusa/biology/integrated/__init__.py`, and `GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` are untouched.

