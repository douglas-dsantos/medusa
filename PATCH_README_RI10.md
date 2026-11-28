# MEDUSA V4.99.0-RI10 Patch Notes

Extends `MEDUSA_RI4` (`4.98.0-RI9`) with minimal wet-lab assay budget optimization proving linearized-FIM-rank insufficiency at `k=1` vs. a 60%-compressed (`144` vs. `360` scalar obs) `bioenergetics_ocr_atp + mitochondrial_damage_mitophagy` `[0.15, 0.50, 1.0]` schedule, forward perturbation-mode SNR discriminability across observation layers, unstressed basal-vs-stress transcriptomics factorial stratification, and multi-arm epistasis sub-threshold quantitative penetrance (`GSE134986`). No Alembic schema migration is required (`0043_transcriptomics_attenuation_audits` remains head; `coupled.py` and `src/medusa/biology/integrated/__init__.py` remain unmodified).

## Modified & Added Files

- `src/medusa/biology/integrated/epistasis_design.py` (`MINIMAL_BUDGET_SCHEMA`, `PERTURBATION_DISCRIMINATION_SCHEMA`, `DEFAULT_SPARSE_TIMEPOINT_SCHEDULES`, `DEFAULT_DISCRIMINATION_MODES`, `evaluate_minimal_assay_budget`, `evaluate_perturbation_mode_discriminability`)
- `src/medusa/biology/integrated_api.py` (`PerturbationModeIn`, `CoupledMinimalBudgetIn`, `CoupledModeDiscriminabilityIn`, `POST /biology/models/coupled-mqc-mtupr/minimal-assay-budget`, `POST /biology/models/coupled-mqc-mtupr/perturbation-mode-discriminability`, updated `GET /biology/integrated-models` with `latest_extension: "4.99.0-RI10"`)
- `src/medusa/transcriptomics/attenuation.py` & `src/medusa/transcriptomics/api.py` (`ATTENUATION_ENGINE_VERSION = "0.4.0-ri10"`, `_classify_basal_stress_stratum`, `basal_perturbation_contrast_id` on `POST /biology/transcriptomics/audits`, `EpistasisArmIn` / `EpistasisDecompositionIn`, `_summarize_missing_arm_penetrance`, `evaluate_multi_arm_epistasis_decomposition`, `POST /biology/transcriptomics/epistasis-decomposition`, updated `GET /biology/transcriptomics` with `latest_extension: "4.99.0-RI10"`)
- `scripts/gse134986/build_api_bundles.py` (`FACTORIAL_BASELINE_SPECS`, opt-in `include_basal_knockdowns=False` default), `scripts/gse134986/ingest_empirical_audit.py` (`basal_perturbation_contrast_id`), `scripts/gse134986/evaluate_basal_and_epistasis_design.py`, `scripts/gse134986/workflow.py` (`epistasis-budget-audit` subcommand & `dossier` registration)
- `tests/test_basal_epistasis_and_budget_ri10.py`, plus `4.99.0-RI10` / `0.4.0-ri10` version assertions in `tests/test_coupled_perturbation_probe_ri6.py`, `tests/test_identifiability_and_concordance_ri7.py`, `tests/test_practical_identifiability_and_coherence_ri8.py`, `tests/test_specificity_and_design_ri9.py`
- `docs/223_basal_epistasis_and_minimal_budget_ri10.md`

## Reproducible Verification Commands

```bash
python scripts/gse134986/workflow.py --workdir data/GSE134986 epistasis-budget-audit
python scripts/gse134986/workflow.py --workdir data/GSE134986 dossier
pytest -o addopts="" -v --tb=short -rs
```

