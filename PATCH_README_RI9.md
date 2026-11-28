# MEDUSA V4.98.0-RI9 Patch Notes

Extends `MEDUSA_RI4` (`4.97.0-RI8`) with multi-dose (`0.25, 0.80`) + early-kinetic (`0.05..1.0`) profile-likelihood experimental design optimization, greedy sequential atomic wet-lab assay scheduling, replicate noise-floor breakdown sweeps, exact-MLE straddled-minimum CI interpolation, and uploaded-GMT confounder-specificity transcriptomics audits (`GSE134986`). No Alembic schema migration is required (`coupled.py` and `src/medusa/biology/integrated/__init__.py` remain unmodified).

## Modified & Added Files

- `src/medusa/biology/integrated/identifiability.py` (shared `_summarize_jacobian_svd` helper)
- `src/medusa/biology/integrated/practical_identifiability.py` (`_validate_profile_controls`, `_solve_profile_likelihood`, exact `(mle_val, 0.0)` interpolation point insertion for straddled narrow valleys)
- `src/medusa/biology/integrated/design_optimizer.py` (`ATOMIC_ASSAY_IDS`, `evaluate_multi_stress_practical_identifiability`, `optimize_sequential_assay_schedule`, `sweep_practical_identifiability_noise`, `validate_stress_levels`, `validate_noise_sd_levels`)
- `src/medusa/biology/integrated_api.py` (`CoupledDesignOptimizationIn`, `CoupledNoiseSweepIn`, `POST /biology/models/coupled-mqc-mtupr/design-optimization`, `POST /biology/models/coupled-mqc-mtupr/noise-breakdown-sweep`, updated `GET /biology/integrated-models` with `latest_extension: "4.98.0-RI9"`)
- `src/medusa/transcriptomics/pipeline.py` (shared `parse_gmt_bytes` helper reused by `parse_gmt_and_run_ora`)
- `src/medusa/transcriptomics/attenuation.py` & `src/medusa/transcriptomics/api.py` (`ATTENUATION_ENGINE_VERSION = "0.3.0-ri9"`, `_fisher_overlap_summary`, `include_uploaded_gene_sets` and `confounder_contrast_id` specificity audits, updated `GET /biology/transcriptomics` with `latest_extension: "4.98.0-RI9"`)
- `scripts/gse134986/ingest_empirical_audit.py`, `scripts/gse134986/evaluate_specificity_and_design.py`, `scripts/gse134986/workflow.py` (`specificity-design-audit` subcommand & `dossier` linkage)
- `tests/test_specificity_and_design_ri9.py`, plus `4.98.0-RI9` / `0.3.0-ri9` release assertions in `tests/test_coupled_perturbation_probe_ri6.py`, `tests/test_identifiability_and_concordance_ri7.py`, `tests/test_practical_identifiability_and_coherence_ri8.py`, `tests/test_gse134986_ri4_workflow.py`
- `docs/222_specificity_confounder_and_design_ri9.md`

## Reproducible Verification Commands

```bash
python scripts/gse134986/workflow.py --workdir data/GSE134986 specificity-design-audit
python scripts/gse134986/workflow.py --workdir data/GSE134986 dossier
pytest -o addopts="" -v --tb=short -rs
```

