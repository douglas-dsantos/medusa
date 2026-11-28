# RI4 — ten work packages and acceptance gates

| Work package | Main implementation | Minimum gate |
|---|---|---|
| RI4.1 Study/sample audit | GEO SOFT parser, 28-GSM contract, duplicate/title/species checks | Exact 28 unique expected GSMs; no title mismatch or duplicate |
| RI4.2 GEO–ENA/SRA crosswalk | Exact BioSample, SRX and sample-alias linkage | Every GSM mapped to one or more unique SRR/ERR/DRR runs; no unmatched runs |
| RI4.3 Acquisition plan | FASTQ list, size/MD5 and disk-reserve planning | Dry-run inspected; adequate free space; HTTPS allowlist |
| RI4.4 FASTQ integrity/QC | Atomic transfer, ENA size/MD5, gzip and SHA-256, FastQC/MultiQC | All files verified; QC reviewed; no automatic trimming/exclusion |
| RI4.5 Reference | GRCh38 Ensembl 97 cDNA/GTF, tx2gene and gene annotation | Source and generated-product hashes verify; transcript IDs match quantifier identifiers |
| RI4.6 Salmon quantification | Salmon 0.14.1 historical-strict, `--noLengthCorrection`, per-GSM run aggregation | All 28 GSMs quantified; FASTQ, reference, index and `quant.sf` hashes verify |
| RI4.7 tximport/DESeq2 | tximport 1.8.0, DESeq2 1.20.0; five pairwise fits and separate factorial analysis | Exact sample/replicate strata; software lock; sessionInfo and outputs retained |
| RI4.8 Published-table comparison | Compare LFC, rank correlation, sign agreement and adjusted-P overlap | Five tables compared; discrepancies retained; no tuning to force agreement |
| RI4.9 MEDUSA bundles | Package sample manifest, descriptive matrix, DE tables and full provenance | Five bundles with artifact hashes and import authorization gates |
| RI4.10 Dossier | Verify all downloaded/source/generated artifacts and output bundles | Explicit status; calibration and biological-validation gates remain false |

The gates establish reproducibility controls, not biological truth. A successful pipeline run is not a validation of the MQC/mtUPR model.
