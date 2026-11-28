# MEDUSA V4.93.0-RI4 — release notes

RI4 introduces a reproducible workflow for the public GSE134986 3′-Tag RNA-seq study. It adds ten operational work packages spanning sample audit, crosswalk, acquisition, QC, reference, Salmon, tximport/DESeq2, published-table comparison, API bundle preparation and a gated dossier.

## Scientific/method rules

- Article methods specify 3′-Tag-seq, GRCh38 Ensembl 97, Salmon 0.14.1 with `--noLengthCorrection`, tximport 1.8.0 defaults and DESeq2 1.20.0 with Benjamini–Hochberg adjustment.
- RI4 records `-l A` and Salmon index k-mer 31 as operational choices because the exact submitter CLI/index command was not recovered.
- The manuscript says genes with more than 10 counts; RI4 operationalizes this as `rowSums(gene-level estimated counts) > 10`. This filter expression must be checked against original scripts if recovered.
- GEO-normalized matrices are used for descriptive QC/signature summaries only. DE results are calculated separately from FASTQ → Salmon → tximport → DESeq2.
- Five pairwise contrasts map to Supplementary Tables 1, 2, 5, 6 and 7. A separate 24-sample factorial model is a MEDUSA reanalysis, not the same estimand.
- The `WT` GEO title is treated as a label; individual non-targeting-control characteristics are preserved.
- Transcriptomic results do not directly measure protein activity, phosphorylation, cleavage, translation, respiration, ROS or mitophagy flux. No transcript-only calibration is permitted.

## Validation record

- Focused RI4 tests: see `BUILD_VALIDATION_RI4.json` in the source and full distribution.
- Rscript, Salmon, FastQC, MultiQC and fasterq-dump were unavailable in the build environment.
- External DNS/network was unavailable. No GEO matrix, FASTQ, Ensembl reference or published supplementary CSV was downloaded or empirically analyzed in the build.
- Automated tests use synthetic fixtures only. The workflow is prepared for execution on a separate machine with the historical toolchain and network access; empirical reproduction remains pending.
- PostgreSQL live migration, full historical suite, model calibration and independent biological validation remain pending.
