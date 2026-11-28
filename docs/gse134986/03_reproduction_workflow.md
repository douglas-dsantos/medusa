# MEDUSA RI4 — operational reproduction workflow

## 1. Prerequisites

- Python 3.11 or later for orchestration and MEDUSA scripts.
- Internet access to NCBI GEO, ENA, Ensembl and PMC.
- R with tximport, DESeq2 and jsonlite for gene-level differential expression.
- Salmon 0.14.1 for historical-strict quantification.
- FastQC and optionally MultiQC for FASTQ quality review.
- Sufficient disk space. The SRA project is multi-gigabyte; reserve at least 15 GB beyond the current FASTQ file total for reference/index, temporary files and working outputs. More may be needed depending on read size, cache and parallelism.

Run `python scripts/gse134986/workflow.py audit-tools` before acquisition. The tool report is saved in `data/GSE134986/logs/external_tool_audit.json`.

## 2. Metadata resolution

```powershell
python scripts\gse134986\workflow.py resolve
```

Outputs include:

- `metadata/raw/GSE134986_family.soft.gz`
- `metadata/raw/SRP216602_read_run.tsv`
- `metadata/sample_manifest.csv`
- `metadata/runs_manifest.tsv`
- `metadata/geo_sample_audit.json`
- `metadata/reconciliation_report.json`

The workflow stops if the 28-sample GEO accession/title contract fails or if the GEO-to-ENA crosswalk is incomplete/ambiguous.

## 3. Obtain processed GEO matrices and the matching annotation

```powershell
python scripts\gse134986\workflow.py download-processed
python scripts\gse134986\workflow.py prepare-reference
python scripts\gse134986\workflow.py combine-processed
```

The ordering is intentional: `combine-processed` uses `gene_annotation.tsv` generated from the Ensembl 97 GTF to harmonize gene identifiers. The combined matrix is written as `processed/combined_normalized_counts.csv`. A separate `processed/combined_log2_normalized_expression.csv` is created using `log2(x+1)` for RI3 candidate-signature/QC operations. These values are submitter-normalized expression, not raw counts, and must not be passed to DESeq2 as raw-count input.

The command requires the sample manifest from metadata resolution. It checks that both GEO matrices have disjoint sample columns whose union exactly matches the expected 28 GSMs and that their gene universes match. Annotation mapping is explicit and the outputs are hashed.

## 4. Obtain published result tables

```powershell
python scripts\gse134986\workflow.py download-supplements
```

The workflow discovers the canonical Supplementary Tables 1, 2, 5, 6 and 7 from the PMC article page, downloads them and records file hashes in `published_reference/supplementary_manifest.json`.

## 5. Build the Salmon index against Ensembl 97

```powershell
python scripts\gse134986\workflow.py salmon-index --historical-strict
```

The index step requires the GRCh38 Ensembl 97 cDNA FASTA from `prepare-reference`. It records the FASTA hash, reference-manifest digest, exact Salmon version, index command log and a deterministic inventory/hash of all index files. If the reference or index changes later, quantification is blocked until the index is rebuilt.

## 6. Plan and download FASTQ

First generate a dry-run plan:

```powershell
python scripts\gse134986\workflow.py download-fastq
```

The command does not download unless `--execute` is provided. Inspect `raw/fastq_download_plan.json`, confirm the estimated size and free disk, then execute:

```powershell
python scripts\gse134986\workflow.py download-fastq --execute
```

Each FASTQ is checked against ENA-reported byte size and MD5, fully decompressed to validate gzip integrity, and assigned a local SHA-256. Interrupted `.part` files are never treated as complete. The downloader restarts a failed transfer rather than appending bytes without validating HTTP Range semantics.

A `--limit` is for a pilot/dry-run only. A partial run selection cannot proceed to the complete 28-sample quantification unless every expected biological sample has all its run files.

## 7. Read quality control

```powershell
python scripts\gse134986\workflow.py qc-fastq --threads 4
```

FastQC is required for this command. MultiQC is run if available. QC is descriptive and does not automatically trim or discard reads. Any trimming/adaptor-processing decision must be justified, versioned and separately recorded; the historical reproduction should not silently add preprocessing absent from the published protocol.

## 8. Quantify with Salmon

```powershell
python scripts\gse134986\workflow.py salmon-quant --historical-strict --threads 4 --library-type A
```

The command uses `--noLengthCorrection`. `-l A` is Salmon automatic library-type detection and is recorded as an operational choice. Verify the detected library type and quantification logs. If the original submitter's exact library-type command cannot be established, report that limitation rather than calling the CLI invocation bit-for-bit identical to the original.

## 9. Run DESeq2 and compare the supplementary tables

```powershell
python scripts\gse134986\workflow.py run-deseq2 --mode historical-strict
python scripts\gse134986\workflow.py compare-supplements --analysis-mode historical-strict
```

Use `--mode modern-reanalysis` only for a separately labeled contemporary toolchain. Do not combine modern and historical results in one result directory.

The R script writes five paper-linked contrast tables and a separately labeled 24-sample factorial reanalysis. It asserts the expected replicate counts (2 × 2 for the DOX comparison; 3 × 3 for each oligomycin comparison). `sessionInfo.txt`, `software_versions.csv`, command logs and the replication run summary are retained.

## 10. Build RI3-compatible import bundles and dossier

```powershell
python scripts\gse134986\workflow.py build-api-bundles --analysis-mode historical-strict
python scripts\gse134986\workflow.py dossier
```

The bundles are preparation artifacts; they are not automatically submitted to the MEDUSA API. Before import, a curator must register and approve the public dataset in the Data Core with the required authorization/license references, enable the non-synthetic data setting explicitly after institutional/legal/security review, and use a researcher/curator account. The app remains research-only and clinical use is not authorized.

The dossier gates remain false until real files and results are present and verified. A successful command or file creation is not a biological validation.
