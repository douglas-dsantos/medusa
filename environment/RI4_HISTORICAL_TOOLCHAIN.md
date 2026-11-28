# RI4 external toolchain and reproducibility notes

## Historical tool versions declared by the study methods

| Component | Version/setting | Role |
|---|---|---|
| Reference | GRCh38, Ensembl release 97 | Transcriptome/GTF reference |
| Salmon | 0.14.1 | Transcript quantification |
| Salmon option | `--noLengthCorrection` | Historical 3′-Tag quantification option |
| Salmon index | `-k 31` | RI4 operational default; exact submitter index command not recovered |
| tximport | 1.8.0 | Transcript-to-gene import, defaults described by the article |
| DESeq2 | 1.20.0 | Gene-level differential expression |
| Gene filter | `rowSums(gene-level estimated counts) > 10` | RI4 operationalization of manuscript prose; original script not recovered |
| Multiple testing | Benjamini–Hochberg | Adjusted p-values |
| `results()` alpha | 0.1 | Explicit independent-filtering target matching the DESeq2 default |

These values are taken from the paper's methods and encoded as preflight requirements. A matching version lock is not a reproducible environment by itself. RI4 records runtime versions, command vectors, session information, source hashes and output hashes.

## Operational choices that are not asserted as historical facts

- `salmon quant -l A` requests Salmon automatic library-type detection. The original submitter's exact CLI flag was not independently recovered from the methods text. Runtime inference must be checked in the Salmon logs.
- FastQC and MultiQC are added by MEDUSA as quality review tools; they are not claimed as parts of the original published pipeline.
- The secondary 24-sample factorial model is a MEDUSA reanalysis. It is not substituted for the five separately defined paper-linked pairwise comparisons.

## Installation strategy

Use an isolated environment or container on a machine with network access. Install historical R/Bioconductor packages only from repositories that still provide the exact archived releases, and record repository snapshots, package source checksums, R version and operating-system image digest. Do not silently replace unavailable historical packages with newer releases while labeling the result `historical-strict`.

The following external executables were not present in the RI4 build environment and were not executed here: `Rscript`, `salmon`, `fastqc`, `multiqc`, `fasterq-dump`. No package installation recipe is declared verified. PostgreSQL and container builds are also unverified.

## Data separation

GEO submitter-normalized matrices are for descriptive QC and signature exploration only. Differential expression is separately computed from Salmon `quant.sf` outputs imported via tximport. Do not feed normalized GEO values into DESeq2 as raw counts. The historical strict pipeline uses the declared 3′-Tag reference/quantification settings, but exact bit-for-bit reproduction cannot be promised without the original submitter's full command logs, reference/index artifacts and execution environment.
