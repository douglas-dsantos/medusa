# MEDUSA V4.93.0-RI3 — transcriptomics integration contract

## 1. Scope

RI3 integrates processed transcriptomics artifacts into the RI2 application. It does not implement a raw-read RNA-seq pipeline. The API accepts a sample manifest, a wide gene-expression CSV, optional externally computed differential-expression results, and an optional GMT gene-set library.

External quantification (e.g. Salmon/kallisto), import/summarization (e.g. tximport), and differential-expression modeling (e.g. DESeq2/edgeR/limma) remain separate, versioned workflows. The imported method, version, design formula, annotation and reference assembly are stored with the analysis.

## 2. Why the data-level distinction matters

The input `data_level` is mandatory:

- `raw_counts`: non-negative integer counts; this endpoint performs QC only.
- `estimated_counts`: non-negative estimated counts; this endpoint performs QC only.
- `normalized_counts`: non-negative normalized values; this endpoint performs QC only.
- `log2_normalized`, `vst`, `rlog`: transformed values eligible for candidate reference-standardized expression summaries.
- `tpm`, `fpkm`: abundance-scale values; no candidate signature scoring is performed by this release.

The service does not normalize counts, transform counts, fit a differential-expression model, or infer significance. When differential results are supplied, they must include `gene_id`, `contrast_id`, `log2FoldChange`, `pvalue`, and `padj`, with declared method/version/design and BH adjustment. MEDUSA validates and summarizes the imported results; it does not recalculate their statistics.

For Salmon/tximport-to-DESeq2 workflows, estimated gene counts and transcript-length offsets must be handled according to the tximport/DESeq2 interface. The current Bioconductor documentation notes that tximport preserves transcript-abundance/count/length matrices and provides offsets for gene-level differential analysis. For 3'-tag RNA-seq, tximport's documentation warns that length correction can introduce bias because the protocol is not length-biased in the same manner as full-length RNA-seq. Therefore data-level and library protocol are retained rather than inferred. See:

- DESeq2 Bioconductor vignette: https://bioconductor.org/packages/release/bioc/vignettes/DESeq2/inst/doc/DESeq2.html
- tximport Bioconductor vignette: https://bioconductor.org/packages/release/bioc/vignettes/tximport/inst/doc/tximport.html
- tximport paper: Soneson C, Love MI, Robinson MD (2015), DOI: 10.12688/f1000research.7563.1

## 3. Input file contracts

### `sample_manifest.csv`

Required columns:

- `sample_id`
- `condition`
- `biological_replicate_id`

Optional columns:

- `technical_replicate_id`
- `batch`
- `tissue`
- `cell_type`

Sample identifiers must be unique. Biological replicate counts are computed from unique `biological_replicate_id` values; technical replicates do not inflate biological sample size.

### `expression_matrix.csv`

Required columns:

- `gene_id`
- `gene_symbol` (optional but required for the candidate-panel scores and symbol-based ORA universe)
- one column for every `sample_id` in the sample manifest, with exact set equality.

Duplicate gene IDs are rejected. Values must be finite. Negative values are rejected for count/abundance levels and allowed only for transformed log2/VST/rlog levels. Raw counts must be integer-valued. The current guardrails are at most 300 samples and 50,000 genes per upload.

### `differential_results.csv` (optional)

Required columns:

- `gene_id`
- `contrast_id`
- `log2FoldChange`
- `pvalue`
- `padj`

Optional `gene_symbol` must agree with the expression matrix mapping when that mapping is present. Unknown genes, duplicate gene/contrast rows, undeclared contrasts and out-of-range probabilities are rejected. The service requires declared `differential_method`, `differential_method_version`, `differential_design_formula` and `multiple_testing_method=Benjamini-Hochberg`.

### `gene_sets.gmt` (optional)

Requires `gene_set_library_name`, version and license reference in the metadata. ORA uses the unique, unambiguous gene symbols measured in the uploaded matrix as its universe. It applies BH across the supplied sets. ORA results are descriptive enrichment evidence, not pathway activation or causality.

The MSigDB collection has human and mouse sets and versioned releases. Its source/version and licensing conditions must be retained by the researcher; MEDUSA does not silently download or embed gene sets. See https://www.gsea-msigdb.org/gsea/msigdb.

## 4. Candidate expression summaries

Three explicitly candidate panels are bundled:

- ISR/ATF4-associated transcript context.
- mtUPR/proteostasis-associated transcript context.
- OMA1/DELE1/HRI/import-stress transcript context.

For log2-normalized/VST/rlog data, each gene is standardized against the declared `reference_condition` sample mean and sample SD; the score is the mean of contributing gene-level Z values. At least three genes with estimable reference variance are required per panel. Duplicate/ambiguous symbols and zero-variance reference genes are excluded and reported.

These are candidate expression summaries only. They do not measure pathway activity, protein abundance/activity, phosphorylation, OMA1-dependent DELE1 cleavage, eIF2alpha phosphorylation, ATF4/ATF5 translation, mitochondrial import competence, OCR, ATP/ADP, membrane potential, ROS or mitophagy flux. mRNA-to-protein relationships are context dependent and influenced by translation, degradation and post-transcriptional regulation (see Samih et al., *Biotechnology Advances*, 2026, DOI: 10.1016/j.biotechadv.2025.108720).

## 5. ORA and enrichment safeguards

The ORA implementation uses a one-sided hypergeometric test. The universe is not all genes in the organism; it is restricted to unique, unambiguous symbols actually measured in the uploaded assay. The selected set is defined by predeclared FDR and absolute-log2-fold-change thresholds. BH correction is applied across the GMT terms supplied for that analysis.

A methodological review found that inappropriate background gene lists and omitted multiple-testing corrections are common sources of unreliable enrichment results (Ziemann et al., 2022, DOI: 10.1371/journal.pcbi.1009935). ORA also has limitations related to correlated genes and overlapping sets. The report records these limits. Ranked GSEA/fgsea is not implemented by this endpoint.

## 6. Links to MEDUSA Core

A transcriptomics analysis can link to:

- model versions as interpretation targets;
- Evidence Registry claims as background/methodological context;
- Data Core variable definitions as candidate observable context.

Links are append-only. Claim status and evidence level are copied as context only; no claim is promoted, curated or adjudicated. A variable link does not create a `Measurement`. Candidate transcript scores remain in the analysis report and are not automatically stored as observed, derived or simulated measurement records.

## 7. Calibration readiness

The calibration gate is deliberately blocked in RI3. Transcriptomics alone cannot calibrate MQC/mtUPR latent states without a validated observation function, explicit parameter-to-observable mapping, paired orthogonal functional measures, identifiability/uncertainty evaluation and independent validation. No optimizer or model-parameter update is invoked.

## 8. Dataset authorization and storage

- Synthetic approved Data Core datasets are accepted for software testing.
- Public-authorized datasets require the explicit setting `MEDUSA_ALLOW_NON_SYNTHETIC_DATA=true`, approved dataset status, and both authorization and license references.
- Restricted pseudonymized datasets are blocked by this endpoint.
- Direct identifiers and patient data are not supported.

Uploaded files are copied into `MEDUSA_TRANSCRIPTOMICS_STORAGE` (default `./var/transcriptomics/<analysis_id>/`) with generated filenames and SHA-256 digests. The filesystem location must remain available across application restarts. The database stores relative paths, sizes and hashes. Retrieval rechecks file integrity. Production use requires durable, access-controlled object storage, retention policy, backup and encryption review.

## 9. API

- `POST /biology/transcriptomics/analyses` (multipart)
- `GET /biology/transcriptomics/analyses`
- `GET /biology/transcriptomics/analyses/{analysis_id}`

The API requires researcher/curator/admin for import and viewer-or-higher for reads.

## 10. Explicit non-goals

- No FASTQ download or read QC.
- No Salmon/kallisto execution.
- No tximport/DESeq2/edgeR/limma execution.
- No auto normalization or auto sample exclusion.
- No causal inference from expression signatures.
- No automatic parameter calibration or model-state update.
- No patient/clinical use.
