# MEDUSA V4.94.0-RI5 — Multi-Contrast Attenuation & Cross-Layer Interpretive Audit

## 1. Objective and Scientific Boundaries

RI5 extends RI3 (`TranscriptomicsAnalysis`) and RI4 (`GSE134986` external RNA-seq reproducibility workflow) with three non-calibrating analytical and audit capabilities:

1. **Multi-contrast GMT Over-Representation Analysis (ORA):** `POST /biology/transcriptomics/analyses` accepts an optional form flag `ora_all_contrasts` (default `false`, preserving RI3's single-contrast guardrail). When `true`, `evaluate_multi_contrast_ora` runs one-sided hypergeometric ORA with per-contrast Benjamini–Hochberg correction against the measured gene-symbol universe independently for each declared contrast.
2. **Descriptive Perturbation Attenuation Summary:** `evaluate_perturbation_attenuation` compares a baseline stress contrast against a perturbed stress contrast (and optional interaction contrast) globally (sign concordance, Spearman correlation across all common genes and baseline-significant genes, lost-significance counts) and per candidate expression panel (`ISR_ATF4_RESPONSE_CANDIDATE`, `MTUPR_PROTEOSTASIS_CANDIDATE`, `MITO_IMPORT_ISR_CONTEXT_CANDIDATE`).
3. **Append-Only Cross-Layer Interpretive Audits:** `POST /biology/transcriptomics/audits` creates an immutable, SHA-256-digested `TranscriptomicsInterpretiveAudit` (`transcriptomics_interpretive_audits`) comparing a persisted `TranscriptomicsAnalysis` (whose on-disk artifacts must pass `verify_artifacts`) with an optional paired baseline/perturbed `coupled_mqc_mtupr_isr` ODE run (`BiologicalModuleRun`).

Hard scientific guardrails enforced in code and schema outputs:
- `statistics_computed_by_medusa`: always `false`
- `parameter_calibration_performed`: always `false`
- `mechanistic_validation_claimed`: always `false`
- `clinical_use_authorized`: always `false`
- Unmeasured cellular layers (protease activation, DELE1 cleavage, HRI kinase activation, eIF2alpha phosphorylation, nuclear ATF4/CHOP protein occupancy, bioenergetic OCR/ATP/membrane potential, mitophagy flux) remain explicitly enumerated in `unmeasured_mechanistic_layers`.

## 2. Database & Migration Hardening (Alembic 0043 + Legacy Fixes)

- Added Alembic revision `0043_transcriptomics_attenuation_audits` creating `transcriptomics_interpretive_audits` with SQLite `BEFORE UPDATE` / `BEFORE DELETE` triggers and PostgreSQL trigger `trg_tx_interpretive_audits_no_update_delete` (43 characters, safely below PostgreSQL's 63-byte `NAMEDATALEN - 1` identifier limit).
- Widened PostgreSQL `alembic_version.version_num` to `VARCHAR(128)` in `alembic/env.py` so MEDUSA's descriptive revision names (>32 chars) migrate cleanly.
- Removed 3 redundant composite-PK `UniqueConstraint` definitions in `src/medusa/domain/models.py` (`uq_lineage_edge`, `uq_model_run_input`, `uq_model_run_output`) that caused `alembic check` reflection drift on PostgreSQL.
- Fixed `0006_longitudinal_visit_registry` and `0018_transactional_promotion_resilience` downgrade/trigger issues (`trg_biopromo_idempotency_no_update_delete`, <= 63 chars). Note: historical optional PostgreSQL tests `v412`, `v413`, and `v417` still contain test assertions expecting >63-char trigger names that PostgreSQL truncates at 63 bytes; those test assertions were intentionally left untouched.

## 3. GSE134986 Pipeline Hardening & External Reference Notes

- Fixed `scripts/gse134986/preflight_env.py` so `salmon` is not checked inside R `installed.packages()`.
- Added centralized `validate_supplementary_csv_file` (`src/medusa/transcriptomics/gse134986/acquisition.py`) rejecting HTML/Proof-of-Work interstitial payloads (`cloudpmc-viewer-pow`). Automated downloads of `1556365_SuppTable{1,2,5,6,7}.csv` from PMC7147832 remain blocked by `cloudpmc-viewer-pow`; human browser download is required before running `compare-supplements` or `build-api-bundles`.
- Hardened `download_file` in `acquisition.py` and `command_download_fastq` in `scripts/gse134986/workflow.py` to support HTTP `Range` (`206 Partial Content`) continuation across transient stream drops, retry short downloads (removing the `"expected"` string-match break bug), skip already-verified FASTQ files idempotently, and add `summarize-factorial` (`scripts/gse134986/summarize_deseq2_factorial.py`).
- Fixed `scripts/gse134986/build_tx2gene.py` so Ensembl GTF annotations splitting `transcript_id` and `transcript_version` produce `<transcript_id>.<transcript_version>` matching Salmon `quant.sf` `Name` values (recovering 169,065 Ensembl 97 transcripts mapped to 60,617 gene symbols; the remaining 8,391 cDNA FASTA transcripts belong to alternate haplotype scaffolds absent from the primary `.97.gtf.gz`).
- Fixed `normalize_coef` in `scripts/gse134986/run_deseq2.R` (`gsub("[^a-z0-9]", "", tolower(x))` with exact interaction target matching) so uppercase gene symbols like `DELE1_KD` and `OMA1_KD` are preserved before character normalization.

## 4. R Reference Replication Note

Using `micromamba` R 4.5.3 with `pimeta 1.1.3`, `cdmeta 1.1.1`, and `metafor 5.2-1`:
- V4.37 (`B=5000`, `seed=20261117`) and V4.38 (`B=25000`, `seed=20261117`) passed `hts_dl` / `hksj` / `reml_hksj_riley` checks against `pimeta` / `metafor`, while `nagashima_parametric_bootstrap_vs_pimeta` remained `review_required` on the lower interval bound.
- V4.34 requires GitHub package `edgemeta`, which is not available on CRAN.

