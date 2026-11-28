# MEDUSA V4.97.0-RI8 Patch Notes

Extends `MEDUSA_RI4` (`4.96.0-RI7`) with profile-likelihood practical identifiability diagnostics, incremental experimental assay prioritization, transcript-panel coherence and model-polarity checks, and transcriptome-wide `OMA1 ∩ DELE1 ∩ HRI` pathway-core / DOX overlap auditing on `GSE134986`.

## Modified & Added Files

- `src/medusa/biology/integrated/identifiability.py` (exports `evaluate_stacked_vector` publicly without altering `coupled.py` or `__init__.py`)
- `src/medusa/biology/integrated/practical_identifiability.py` (`CANDIDATE_LAB_ASSAYS`, `profile_parameter_likelihood`, `compare_practical_identifiability_layers`, `rank_experimental_assay_designs`)
- `src/medusa/biology/integrated_api.py` (`POST /biology/models/coupled-mqc-mtupr/practical-identifiability`, `POST /biology/models/coupled-mqc-mtupr/assay-design-ranking`, updated `GET /biology/integrated-models` with `latest_extension: "4.97.0-RI8"`)
- `src/medusa/transcriptomics/attenuation.py` & `src/medusa/transcriptomics/api.py` (`ATTENUATION_ENGINE_VERSION = "0.2.0-ri8"`, baseline direction-coherence / overshoot classification, empirical-vs-ODE polarity alignment flags, updated `GET /biology/transcriptomics` with `latest_extension: "4.97.0-RI8"`)
- `scripts/gse134986/discover_pathway_core.py`, `scripts/gse134986/workflow.py` (`pathway-core-audit` subcommand & `dossier` artifact linkage)
- `tests/test_practical_identifiability_and_coherence_ri8.py`, `tests/test_coupled_perturbation_probe_ri6.py`, `tests/test_identifiability_and_concordance_ri7.py`, `tests/test_gse134986_ri4_workflow.py`
- `docs/221_practical_identifiability_coherence_and_pathway_core_ri8.md`

## Reproducible Verification Commands

```bash
python scripts/gse134986/workflow.py --workdir data/GSE134986 pathway-core-audit
python scripts/gse134986/workflow.py --workdir data/GSE134986 dossier
pytest -o addopts="" -v --tb=short tests/test_practical_identifiability_and_coherence_ri8.py tests/test_identifiability_and_concordance_ri7.py tests/test_coupled_perturbation_probe_ri6.py tests/test_transcriptomics_attenuation_ri5.py tests/test_gse134986_ri4_workflow.py
```

