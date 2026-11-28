# MEDUSA RI4 — predeclared statistical analysis plan

**Plan ID:** `MEDUSA-RI4-GSE134986-AP-v1`  
**Status:** predeclared workflow specification; actual data analysis has not been run in the current build environment.  
**Primary paper:** Guo et al. (2020), DOI `10.1038/s41586-020-2078-2`.

## 1. Data layers kept separate

| Data layer | Permitted use in this workflow | Not permitted |
|---|---|---|
| GEO submitter-provided `normalized_counts` | sample QC, descriptive summaries, exploratory signature scoring after `log2(x+1)` transform | DESeq2 raw-count input; automatic calibration |
| Salmon `quant.sf` estimates | tximport and the declared DESeq2 analysis | re-label as raw instrument counts |
| DESeq2 result tables | differential-expression result review and supplementary-table comparison | direct interpretation as protein activity |
| Enrichment output | pathway/gene-set hypothesis generation | proof of pathway activation or causal mechanism |
| MQC/mtUPR simulation output | contextual comparison with observations | treating simulated values as measured biology |

DESeq2 is not designed to take already-normalized/transformed values as raw counts. The primary differential-expression script therefore consumes Salmon quantifications through tximport and does not use the GEO normalized matrices as DESeq2 input.

## 2. Historical reproduction mode

The methods section of the primary publication specifies:

- 3'-Tag RNA-seq;
- human reference transcriptome GRCh38, Ensembl release 97;
- Salmon 0.14.1 with `--noLengthCorrection`;
- tximport 1.8.0 with default settings;
- retain genes with more than 10 counts;
- DESeq2 1.20.0;
- Benjamini–Hochberg adjusted P values.

The `historical-strict` mode checks the declared Salmon, tximport and DESeq2 versions. The Ensembl 97 reference files are version-specific and are checksummed after download. The transcript-to-gene map preserves versioned transcript IDs so they can match the identifiers in Salmon `quant.sf`; stable gene IDs are normalized separately for gene-level mapping.

The publication does not specify every command-line option used by the submitter. The workflow records `-l A` (Salmon automatic library-type detection) as an operational setting, not as a verified historical command-line argument. Salmon index k-mer 31 is also recorded as an operational setting. A reproduction claim must include the quantification manifest and logs.

`DESeq2::results()` is called with `alpha=0.1`, the default filtering target in the declared DESeq2 release, and BH adjustment. This is retained explicitly for traceability. The p-value threshold used later for descriptive reporting (for example, adjusted P < 0.05) is not a claim that the publication used that exact threshold for every table.

## 3. Paper-linked pairwise models

Each comparison is fitted as a separate two-condition model with `design = ~ condition` after selecting only the samples in the relevant perturbation stratum. The DOX comparison remains separate. The five table-to-contrast mappings are in `contrast_plan_v1.json`.

Filtering is applied to gene-level estimated counts using `rowSums(counts(dds)) > 10`. This is RI4's explicit operationalization of the manuscript's prose (“genes with more than 10 counts”); the exact original executable script and filter expression were not recovered. The implementation must not be described as bit-for-bit identical until the original analysis code or complete command logs are available. Actual numerical comparability must still be assessed.

## 4. Secondary factorial reanalysis

A second model uses the 24 non-DOX samples:

`~ perturbation + condition + perturbation:condition`

This model estimates:

- the oligomycin effect in the reference control stratum;
- the baseline perturbation contrast in the untreated reference condition;
- each perturbation-by-oligomycin interaction;
- the oligomycin effect within each knockdown stratum as the sum of the main condition and interaction coefficients.

The interaction is a difference-in-differences estimand. It must not be substituted for the independent two-group estimates in Supplementary Tables 2, 5, 6 or 7. Coefficient names are resolved by normalized semantic tokens and the script fails closed if a coefficient cannot be uniquely identified.

## 5. Supplementary-table comparison

The comparison tool reports, for each of tables 1, 2, 5, 6 and 7:

- common gene count and genes present only in either result;
- Spearman correlation of log2 fold changes;
- mean absolute log2 fold-change difference;
- sign concordance among non-zero effects;
- number of adjusted-P significant genes;
- Jaccard overlap of significant-gene sets.

No universal pass/fail threshold is applied. Similarity is diagnostic, not proof of reproducibility or biological truth. Any discrepancy is investigated, not tuned away.

## 6. Multiple testing and gene-set enrichment

The primary differential-expression results use the method-reported BH-adjusted P values. Enrichment libraries must be supplied by the researcher as versioned GMT files. The exact library name, version, source, license/authorization reference and tested-gene universe must accompany any enrichment result. Enrichr is mentioned in the publication; RI4 does not claim to reproduce Enrichr results unless the same collection/version and universe are recovered and recorded.

## 7. Transcriptomic signature limits

ISR/ATF4, mtUPR/proteostasis and OMA1-DELE1-HRI gene panels are candidate expression signatures. They are not validated activity scores. Transcript abundance does not directly measure protein abundance, cleavage, localization, phosphorylation, kinase activity, translation or organelle function.

## 8. Calibration policy

No MQC/mtUPR parameter calibration is permitted from this transcriptomic dataset alone. Calibration requires a declared observation model, compatible functional measurements, identifiable parameters, an uncertainty analysis, predeclared objective and independent validation. Transcript-level association with a simulated proxy is not sufficient.
