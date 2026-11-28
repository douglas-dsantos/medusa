# RI4 — references and method decisions

## Primary study

Guo X, Aviles G, Liu Y, et al. **Mitochondrial stress is relayed to the cytosol by an OMA1-DELE1-HRI pathway.** *Nature*. 2020;579:427–432. DOI: `10.1038/s41586-020-2078-2`. PMCID: `PMC7147832`.

- Full text: https://pmc.ncbi.nlm.nih.gov/articles/PMC7147832/
- GEO: https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE134986
- BioProject: https://www.ncbi.nlm.nih.gov/bioproject/PRJNA557038
- SRA study: `SRP216602`

The paper describes mitochondrial stress-dependent OMA1 cleavage of DELE1, cytosolic DELE1 interaction with HRI, and signaling into the eIF2α/ATF4 integrated stress response. This is the mechanism motivating the dataset selection; RI4 does not infer its activity from RNA abundance alone.

## Published RNA-seq methods transcribed into the software lock

The paper's methods state 3′-Tag-seq, GRCh38/Ensembl release 97, Salmon v0.14.1 with `--noLengthCorrection`, tximport v1.8.0 with default settings, retention of genes with more than 10 counts, and DESeq2 v1.20.0 with Benjamini–Hochberg adjusted P values.

The manuscript's prose does not expose every line of the original executable script. RI4 therefore:

1. Enforces the explicitly stated software versions and reference release in historical-strict mode.
2. Explicitly maps the phrase “genes with more than 10 counts” to `rowSums(gene-level estimated counts) > 10`; this operationalization must be checked against the original script if it becomes available.
3. Records Salmon `-l A` as an operational library-type autodetection choice; the original submitter's exact CLI flag was not recovered.
4. Records Salmon index k-mer 31 as an operational choice, not a verified historical command detail.
5. Does not claim bit-for-bit reproduction without the original FASTQ processing logs, exact reference/index artifacts and original analysis script.

## Supplementary tables used for comparison

The primary manuscript provides DESeq2 result tables for the comparisons below. RI4 treats the mapping as a predeclared comparison plan:

| Table | Comparison | Reported biological replication | RI4 output |
|---|---|---:|---|
| Supplementary Table 1 | DOX 50 versus DOX 0 in the control stratum | 2 per group | `supp_table_1_dox50_vs_dox0.csv` |
| Supplementary Table 2 | Oligomycin versus untreated control | 3 per group | `supp_table_2_control_oligomycin_vs_untreated.csv` |
| Supplementary Table 5 | Oligomycin versus untreated in OMA1-KD | 3 per group | `supp_table_5_oma1_kd_oligomycin_vs_untreated.csv` |
| Supplementary Table 6 | Oligomycin versus untreated in DELE1-KD | 3 per group | `supp_table_6_dele1_kd_oligomycin_vs_untreated.csv` |
| Supplementary Table 7 | Oligomycin versus untreated in HRI-KD | 3 per group | `supp_table_7_hri_kd_oligomycin_vs_untreated.csv` |

The separate 24-sample factorial model is a MEDUSA secondary reanalysis. It is not interchangeable with the five separate pairwise contrasts.

## Public data and crosswalk

- GEO sample identifiers: 28 GSM records in the versioned sample contract.
- BioProject: `PRJNA557038`.
- SRA study: `SRP216602`.
- ENA file-reports provide run accession, FASTQ URLs, MD5 and byte-size metadata. RI4 uses exact BioSample, SRA experiment and ENA sample-alias links; it does not infer run identifiers from accession numbering or sample-title similarity.

The publication's data availability statement reports no restrictions on the deposited RNA-seq data. MEDUSA still requires an approved dataset record and authorization/license provenance before importing non-synthetic material into its API.

## Statistical interpretation boundaries

- GEO submitter-normalized matrices are for descriptive QC and candidate-expression summaries only.
- Differential expression uses Salmon `quant.sf` through tximport and DESeq2; the normalized GEO matrix is not used as raw-count input.
- The comparison with published tables is diagnostic and has no universal pass threshold.
- RNA abundance does not directly measure protein activity, phosphorylation, proteolytic cleavage, translation, oxygen consumption, ATP/ADP, ROS, membrane potential or mitophagy flux.
- No transcript-only calibration of MQC/mtUPR parameters, biological-age inference, clinical decision or therapeutic claim is authorized.
