# MEDUSA V4.93.0-RI3 — transcriptomics integration

## Release identity

- Historical application core: `4.63.0` (unchanged).
- Reconstructed biological branch: `4.84.0-R` through `4.93.0-R` (unchanged).
- Integration baseline: `4.93.0-RI2`.
- Integration release: `4.93.0-RI3`.
- Transcriptomics ingestion engine: `1.0.0`.
- Data scope: synthetic by default; approved public datasets only when non-synthetic ingestion is explicitly enabled and the Data Core dataset has authorization and license references.
- Clinical use: not authorized. No identifiable patient data.

## What is new

1. Strict transcriptomics metadata contract: organism, tissue/cell context, assay, data level, quantifier/normalization, annotation/genome release, reference group, contrasts, differential method, and analysis-plan status.
2. Sample-manifest and expression-matrix validators; gene/sample identifiers must reconcile exactly, duplicate IDs are rejected, values must be finite, and raw counts must be integer-valued/nonnegative.
3. Descriptive per-sample QC, condition and biological-replicate summaries; no automatic sample exclusion.
4. Import and validation of externally computed differential-expression result tables (DESeq2/edgeR/limma etc. are not executed by this API). BH-adjusted p-values and declared design/method/version are required.
5. Candidate ISR/mtUPR/import-stress expression panels for transformed log2/VST/rlog matrices, normalized against an explicitly named reference condition. Scores are transcript-expression summaries, not pathway activity.
6. Optional GMT over-representation analysis with an explicit measured-gene universe and BH correction across the supplied gene sets.
7. Interpretive-only links from candidate expression panels to MQC/mtUPR model proxies. No numerical state update, parameter fitting or calibration.
8. Immutable transcriptomics analysis registry and typed links to model versions, Evidence Registry claims and Data Core variable definitions.
9. Uploaded source artifacts are saved locally under a generated analysis directory with SHA-256 digests; integrity is rechecked on read.
10. Calibration gate remains blocked until functional orthogonal observations, explicit observation functions, identifiability/uncertainty and independent validation are supplied.

## New API

- `POST /biology/transcriptomics/analyses` — multipart import of sample manifest, expression matrix, optional differential results and optional GMT.
- `GET /biology/transcriptomics/analyses` — list immutable analysis records.
- `GET /biology/transcriptomics/analyses/{analysis_id}` — retrieve reports, artifact integrity and typed links.

## Data policy

- `synthetic` datasets with approved status are accepted for software testing.
- `public_authorized` datasets require `MEDUSA_ALLOW_NON_SYNTHETIC_DATA=true`, approved Data Core status, an authorization reference and a license reference.
- `restricted_pseudonymized` datasets are blocked by this endpoint.
- Direct identifiers and patient data are not supported. Dataset approval and legal authorization remain institutional responsibilities.

## Statistical and scientific boundaries

- The API does not download FASTQ, run Salmon/kallisto, run tximport, or execute DESeq2/edgeR/limma. It ingests matrices and differential results produced by declared external workflows and validates their metadata/schema.
- Count-level matrices are QC'd, not normalized or tested by this service.
- Imported differential results are summarized; their test statistics are not recomputed.
- Candidate signature scores require log2-normalized, VST or rlog data and an explicit reference condition.
- ORA uses only unique/unambiguous gene symbols measured in the uploaded matrix as its universe. GMT source/version/license must be supplied.
- No biological model parameters are calibrated. Transcript abundance does not directly measure protein abundance/activity, phosphorylation, proteolytic cleavage, OCR, ATP/ADP, membrane potential or mitophagy flux.
- No data from GSE134986 was downloaded or analyzed in this build; test fixtures are synthetic.

## Database

Alembic head: `0042_transcriptomics_analysis_registry`. The migration adds append-only `transcriptomics_analyses` and `transcriptomics_analysis_links` with SQLite/PostgreSQL trigger definitions. PostgreSQL live execution remains to be tested.
