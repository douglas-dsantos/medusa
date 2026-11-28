# MEDUSA 4.95.0-RI6 — Empirical Multi-Contrast Ingestion, Paired Perturbation Probe & History Consolidation

## Scope & Architecture

`4.95.0-RI6` extends the `4.94.0-RI5` multi-contrast attenuation and interpretive audit architecture so the empirical `GSE134986` RNA-seq results (`Salmon 0.14.1` -> `tximport 1.8.0` -> `DESeq2 1.20.0`, `R 3.5.1`) can be bundled, ingested end-to-end through MEDUSA's APIs into an isolated SQLite/artifact store, and audited side-by-side against paired synthetic MQC-mtUPR-ISR ODE attenuation probes.

## Key Capabilities Added

1. **Opt-In Cross-Source DE Gene Universe (`src/medusa/transcriptomics/`)**
   - `TranscriptomicsMetadata.allow_unmatched_differential_gene_ids` (`bool = False`) in `contracts.py`.
   - Strict rejection (`422 unknown gene_id`) remains the default whenever external DE gene IDs are absent from the expression matrix.
   - When `allow_unmatched_differential_gene_ids=true` is explicitly declared, `pipeline.py` accepts externally quantified Ensembl 97 gene IDs, tracks per-contrast outside-matrix counts, and includes unambiguous external DE symbols in the hypergeometric ORA universe (`gene_universe_mode = "expression_matrix_and_external_differential_symbols"`).
   - `GET /biology/transcriptomics` preserves `integration_release: "4.93.0-RI3"` and `milestone_extension: "4.94.0-RI5"` while advertising `latest_extension: "4.95.0-RI6"` and `supports_unmatched_differential_gene_ids: true`.

2. **Coupled MQC-mtUPR-ISR Paired Attenuation Probe (`src/medusa/biology/integrated/`)**
   - `perturbation.py` (re-exported via `medusa.biology.integrated`) adds frozen `AttenuationModifiers` (`stress_to_isr_scale`, `isr_activation_scale`, `mtupr_activation_scale`, `damage_to_import_scale` in `[0, 1]`), `apply_attenuation_modifiers(...)`, and `simulate_paired_attenuation_probe(...)`.
   - `POST /biology/models/coupled-mqc-mtupr/perturbation-probe` in `integrated_api.py` runs baseline and modifier-attenuated coupled ODE integrations, persists both append-only `BiologicalModuleRun` records via `append_run`, returns `baseline_run_id`, `perturbed_run_id`, `audit_ready_pair`, and `attenuation_summary` ready for `POST /biology/transcriptomics/audits`.
   - `GET /biology/integrated-models` preserves `integration_release: "4.93.0-RI2"` while advertising `latest_extension: "4.95.0-RI6"` and `supports_perturbation_probe: true`.

3. **Real `GSE134986` Multi-Contrast Bundle & Isolated Empirical API Audit (`scripts/gse134986/`)**
   - `build_api_bundles.py` preserves strict rejection of PMC `cloudpmc-viewer-pow` Proof-of-Work HTML by default, adds opt-in `--allow-pending-supplements` (recording `"published_supplements_status": "blocked_by_pmc_pow_challenge"`), and adds `build_multi_contrast_ri5_bundle(...)` / `--build-multi-contrast-ri5` generating `GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip` (28 samples, 15,461-gene log2 matrix, 5 pairwise + optional 3 factorial interaction DESeq2 contrasts annotated via Ensembl 97 `gene_annotation.tsv`, candidate `gene_sets.gmt`, and strict `TranscriptomicsMetadata`-valid `metadata.json`).
   - `ingest_empirical_audit.py` and `workflow.py` (`build-ri5-bundle`, `ingest-empirical-audit`) initialize an isolated Alembic-migrated SQLite database and artifact directory under `work/api_ingest/`, register `GSE134986` as `public_authorized` (`MEDUSA_ALLOW_NON_SYNTHETIC_DATA=true`), upload the multi-contrast bundle with `ora_all_contrasts=true`, execute paired `OMA1_KD`, `DELE1_KD`, and `HRI_KD` pathway-attenuation probes, persist 3 immutable `TranscriptomicsInterpretiveAudit` records, and emit `work/reports/empirical_ri6_audit_summary.json`.

4. **ChatGPT History Consolidation (`scripts/consolidate_chat_history.py`, `docs/history/`)**
   - Preserves verbatim text from retrieved ChatGPT share #8 (`6af77cae-61e8-83e9-ad9e-7aa6489a6a6d`) in `docs/history/CHAT_08_VERBATIM.md` and `docs/history/chat_08_verbatim.json`.
   - Indexes all 9 chronological ChatGPT sessions (`chat_00_base`..`chat_08`), local RI4/RI5/RI6 milestones, and the 7 distinct unretrieved `/share/` URLs blocked behind Cloudflare `challenge-platform` without fabricated transcripts, plus CLI `--conversations-json` and `--html-dir` importers.

## Observed Empirical `GSE134986` Execution Summary

- Analysis ID: `TX-GSE134986-RI5-MULTI-HISTORICAL_STRICT` (`28` samples, `8` contrasts, `112,676` DE rows, `1,330` unique unmatched Ensembl 97 gene IDs outside GEO submitter matrix, `16,115` expanded ORA universe symbols).
- Interpretive audits (`TXA-GSE134986-OMA1_KD`, `TXA-GSE134986-DELE1_KD`, `TXA-GSE134986-HRI_KD`):
  - All 3 persisted with `audit_digest_valid = true`, `artifact_integrity_valid = true`, and `analysis_digest_valid = true`.
  - Each audit evaluates `2` directionally consistent attenuation panels (`ISR_ATF4_RESPONSE_CANDIDATE`, `MTUPR_PROTEOSTASIS_CANDIDATE`), `0` discordant/ambiguous panels, and `1` undifferentiated context panel (`MITO_IMPORT_ISR_CONTEXT_CANDIDATE`).
- Scientific guardrails remain strictly locked:
  - `statistics_computed_by_medusa: false`
  - `parameter_calibration_performed: false`
  - `mechanistic_validation_claimed: false`
  - `clinical_use_authorized: false`

