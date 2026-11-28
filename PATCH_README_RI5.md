# MEDUSA V4.94.0-RI5 Patch Notes

This update continues the MEDUSA repository across three coordinated workstreams:

## Track 1 — `GSE134986` Workflow Hardening & Factorial Summary
- Fixed `scripts/gse134986/preflight_env.py` R-package check separation (`HISTORICAL_R_PACKAGES`).
- Added `validate_supplementary_csv_file` in `src/medusa/transcriptomics/gse134986/acquisition.py` and wired it into `workflow.py` (`download-supplements`, `dossier`) and `scripts/gse134986/build_api_bundles.py` so PMC Proof-of-Work HTML payloads (`cloudpmc-viewer-pow`) cannot be marked as valid CSVs.
- Hardened `download_file` in `acquisition.py` and `download-fastq` in `scripts/gse134986/workflow.py` for HTTP `Range` (`206`) resume, transient short-read retries, and idempotent skip of verified `.fastq.gz` artifacts.
- Added `scripts/gse134986/summarize_deseq2_factorial.py` and the `summarize-factorial` subcommand in `workflow.py`.
- Fixed `scripts/gse134986/build_tx2gene.py` to append `transcript_version` when Ensembl GTF separates `transcript_id` and `transcript_version`, aligning `tx2gene.tsv` with Salmon `quant.sf`.
- Fixed `normalize_coef` / `find_interaction_coef` in `scripts/gse134986/run_deseq2.R` to lowercase before stripping non-alphanumeric characters, preventing `DELE1_KD`/`OMA1_KD` coefficient collisions in the 24-sample factorial fit.

## Track 2 — Structural Schema, Migration & PostgreSQL Validation
- Widened `alembic_version.version_num` to `VARCHAR(128)` on PostgreSQL (`alembic/env.py`).
- Fixed `0006_longitudinal_visit_registry` and `0018_transactional_promotion_resilience` trigger/downgrade issues (`trg_biopromo_idempotency_no_update_delete`).
- Removed duplicate composite-PK `UniqueConstraint` declarations on `MeasurementLineage`, `ModelRunInput`, and `ModelRunOutput` in `src/medusa/domain/models.py` for clean PostgreSQL `alembic check`.
- Added `tests/test_alembic_roundtrip_regression.py` and `tests/test_postgres_head_optional.py`.

## Track 3 — `4.94.0-RI5` Multi-Contrast ORA & Cross-Layer Interpretive Audits
- Added `src/medusa/transcriptomics/attenuation.py` (`evaluate_multi_contrast_ora`, `evaluate_perturbation_attenuation`, `audit_cross_layer_concordance`, `audit_report_digest`).
- Added ORM model `TranscriptomicsInterpretiveAudit` (`src/medusa/domain/models.py`), added it to `IMMUTABLE_RECORD_TYPES`, and created Alembic migration `0043_transcriptomics_attenuation_audits`.
- Extended `src/medusa/transcriptomics/pipeline.py` (`ora_all_contrasts`) and `src/medusa/transcriptomics/api.py` (`GET /biology/transcriptomics`, `POST/GET /biology/transcriptomics/audits`).
- Added `tests/test_transcriptomics_attenuation_ri5.py` and `docs/218_multi_contrast_attenuation_audit_ri5.md`.

