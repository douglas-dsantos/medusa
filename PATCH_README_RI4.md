# Applying MEDUSA V4.93.0-RI4 patch

## Exact base

This patch is intended for `MEDUSA_V4_93_RI3_Integrated_Source.zip` (integration release `4.93.0-RI3`, historical application core `4.63.0`). It is not a patch for the V4.93-RI1, RI2, reconstructed snapshot branch, or the RI3 complete-history distribution without first extracting the integrated source tree.

## Safe application

1. Stop the MEDUSA API and background workers.
2. Make a complete backup of the RI3 source folder and database.
3. Extract this patch at the root of the RI3 integrated source folder, preserving relative paths and allowing replacement of files with the same path.
4. Confirm `INTEGRATION_VERSION.txt` contains `4.93.0-RI4`.
5. Run `python -m compileall -q src scripts tests`.
6. Run the focused RI4 and regression tests listed in `BUILD_VALIDATION_RI4.json`.
7. Run `python scripts/gse134986/workflow.py --help` and `audit-tools`.

RI4 adds an external study-processing workflow and does not add an Alembic database migration. Do not run or invent a migration for this patch. Existing RI3 database tables remain unchanged.

## Data and external tools

The patch contains code, manifests, tests and documentation only. It does not contain GEO matrices, FASTQ, Ensembl reference files, Salmon indexes or results from the real GSE134986 study. The workflow downloads these only when explicitly invoked. FASTQ acquisition is dry-run by default; inspect the plan and disk-space reserve before adding `--execute`.

Historical-strict execution requires the declared external versions (Salmon 0.14.1, tximport 1.8.0, DESeq2 1.20.0, GRCh38 Ensembl 97), plus network access. FastQC is required for QC; MultiQC is optional. These tools were not installed or executed in the RI4 build environment.

Do not interpret successful software tests as empirical reproduction, model calibration or biological validation. Clinical use is not authorized.
