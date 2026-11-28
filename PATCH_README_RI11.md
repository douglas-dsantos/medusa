# MEDUSA V4.100.0-RI11 Patch Notes

Extends `MEDUSA_RI4` (`4.99.0-RI10`) with condition-wise transcriptomics replicate dispersion/heteroscedasticity auditing, `lfcSE`-aware cross-arm Errors-in-Variables (York/Deming + Cochran $Q/I^2$) effect-scaling auditing, a joint 11-parameter + nuisance (`oma1_kd_efficacy_scale`, `dele1_basal_state_shift`) identifiability frontier audit across candidate assay budgets, and minimax/Monte Carlo BIC hypothesis discrimination (`H1_partial_oma1_leakage` vs. `H2_oma1_independent_bypass` vs. `H3_basal_preshift_attenuation`). No Alembic schema migration is required (`0043_transcriptomics_attenuation_audits` remains head; `coupled.py`, `src/medusa/biology/integrated/__init__.py`, and `GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` remain unmodified).

## Modified & Added Files

- `src/medusa/transcriptomics/pipeline.py` (`parse_differential_results` preserves optional `lfcSE` in `rows_by_contrast` without altering `differential_summary` digests)
- `src/medusa/transcriptomics/attenuation.py` & `src/medusa/transcriptomics/api.py` (`ATTENUATION_ENGINE_VERSION = "0.5.0-ri11"`, `evaluate_condition_replicate_dispersion`, `evaluate_cross_arm_effect_scaling`, `ReplicateDispersionAuditIn`, `EffectScalingAuditIn`, `POST /biology/transcriptomics/replicate-dispersion`, `POST /biology/transcriptomics/effect-scaling`, updated `GET /biology/transcriptomics` with `latest_extension: "4.100.0-RI11"`)
- `src/medusa/biology/integrated/hypothesis_identifiability.py` (`HYPOTHESIS_FRONTIER_SCHEMA`, `HYPOTHESIS_DISCRIMINATION_SCHEMA`, `evaluate_joint_nuisance_identifiability_frontier`, `evaluate_hypothesis_discrimination`)
- `src/medusa/biology/integrated_api.py` (`CoupledJointFrontierIn`, `CoupledHypothesisDiscriminationIn`, `POST /biology/models/coupled-mqc-mtupr/joint-nuisance-frontier`, `POST /biology/models/coupled-mqc-mtupr/hypothesis-discrimination`, updated `GET /biology/integrated-models` with `latest_extension: "4.100.0-RI11"`)
- `scripts/gse134986/evaluate_heteroscedasticity_and_model_selection.py` & `scripts/gse134986/workflow.py` (`heteroscedasticity-hypothesis-audit` subcommand & `dossier` registration)
- `tests/test_heteroscedasticity_and_model_selection_ri11.py`, plus `4.100.0-RI11` / `0.5.0-ri11` version assertions in `tests/test_coupled_perturbation_probe_ri6.py`, `tests/test_identifiability_and_concordance_ri7.py`, `tests/test_practical_identifiability_and_coherence_ri8.py`, `tests/test_specificity_and_design_ri9.py`, and `tests/test_basal_epistasis_and_budget_ri10.py`
- `docs/224_heteroscedasticity_eiv_scaling_and_model_selection_ri11.md`

## Reproducible Verification Commands

```bash
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python scripts/gse134986/workflow.py heteroscedasticity-hypothesis-audit
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python scripts/gse134986/workflow.py dossier
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 pytest -o addopts="" -v --tb=short -rs
```

