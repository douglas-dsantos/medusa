# MEDUSA V4.95.0-RI6 Patch Notes

Extends `MEDUSA_RI4` (`4.93.0-RI4` + `4.94.0-RI5`) with empirical multi-contrast API ingestion, paired pathway-attenuation probes, and project chat history consolidation.

## Modified & Added Files

- `scripts/consolidate_chat_history.py` + `docs/history/` (`PROJECT_EVOLUTION_INDEX.md`, `project_history_index.json`, `CHAT_08_VERBATIM.md`, `chat_08_verbatim.json`)
- `src/medusa/transcriptomics/contracts.py`, `src/medusa/transcriptomics/pipeline.py`, `src/medusa/transcriptomics/api.py` (opt-in `allow_unmatched_differential_gene_ids`)
- `src/medusa/biology/integrated/perturbation.py`, `src/medusa/biology/integrated/__init__.py`, `src/medusa/biology/integrated_api.py` (`POST /biology/models/coupled-mqc-mtupr/perturbation-probe`)
- `scripts/gse134986/build_api_bundles.py`, `scripts/gse134986/ingest_empirical_audit.py`, `scripts/gse134986/workflow.py` (`--allow-pending-supplements`, `--build-multi-contrast-ri5`, `build-ri5-bundle`, `ingest-empirical-audit`)
- `tests/test_coupled_perturbation_probe_ri6.py`, `tests/test_gse134986_ri4_workflow.py`
- `docs/219_empirical_ingestion_and_perturbation_probe_ri6.md`

## Reproducible Verification Commands

```bash
python scripts/gse134986/workflow.py --workdir data/GSE134986 build-ri5-bundle --allow-pending-supplements
python scripts/gse134986/workflow.py --workdir data/GSE134986 ingest-empirical-audit
python scripts/gse134986/workflow.py --workdir data/GSE134986 dossier
pytest tests/test_coupled_perturbation_probe_ri6.py tests/test_transcriptomics_attenuation_ri5.py tests/test_gse134986_ri4_workflow.py -q
```

