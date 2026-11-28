# MEDUSA V4.41.0 — Robust Paired Inference & Sequential Reference Adapter

## 1. Purpose

V4.41 adds robust paired-difference summaries to the synthetic predictive benchmark and an optional export/adapter for the R package `seqcomp` 0.3.0. It is additive to V4.40; fixed-horizon paired t intervals, campaign extension and resource ledgers remain available.

## 2. Distinct estimands

For candidate and baseline loss on the same outer synthetic replication, define `d_i = loss(candidate)_i - loss(baseline)_i`. Negative values favour the candidate.

The V4.41 report deliberately separates:

- Mean paired difference: the mean loss difference, with outer-replication MCSE.
- Median paired difference: a robust location estimand. The sign test tests a zero median under iid paired differences from a continuous difference distribution; when observed zero differences occur, the sign-test p-value is withheld rather than assuming equiprobable nonzero signs. The order-statistic confidence interval is finite-sample distribution-free under iid continuous paired differences; if the sample is too small for a finite interval or ties are present, the interval is withheld.
- 20% trimmed mean: a different robust location estimand; an ordinary paired-difference percentile bootstrap interval is provided as a fixed-horizon approximation.
- Bootstrap intervals for mean and median: percentile intervals for sensitivity analysis, not anytime-valid confidence sequences.
- MAD, sample skewness, excess kurtosis, absolute-tail ratio and maximum standardized deviation: screening diagnostics only. These do not establish existence of finite moments or identify a distribution with certainty.

No estimand is substituted for another. A robust median result is not described as superiority in the mean score. The report does not generate margin-based superiority or non-inferiority labels.

## 3. Bootstrap details and limitations

Outer paired differences are resampled as complete paired units. Candidate and baseline scores are first differenced within each outer replication, preserving pairing. The percentile bootstrap uses a deterministic endpoint-specific seed and bounded batches to avoid materializing the full resampling index matrix.

Percentile bootstrap intervals are approximate. They may be unstable in very small samples or under extreme tails; they do not repair dependence between outer replications, informative model-fit failures, or infinite-variance score differences. The exact median order-statistic interval has a separate continuous-iid assumption and is withheld for tied observed differences. The exact sign test concerns the median/sign probability, not the mean.

Familywise multiplicity for the declared scenario/method/metric/level comparison family is handled by Bonferroni. The campaign must be complete and have no outer fit failures before the report marks inferential gates as met. Even then, the bootstrap trimmed-mean interval remains an approximate fixed-horizon procedure.

## 4. Optional sequential reference using `seqcomp`

CRAN `seqcomp` 0.3.0 supports asymptotic confidence sequences for unbounded score differences under finite-variance assumptions. Its documentation explicitly notes that CRPS is unbounded and is not eligible for its finite-sample Hoeffding/empirical-Bernstein bounds or finite-sample e-processes; `cs_asymptotic()` is the relevant comparison. This is **asymptotic**, not a finite-sample distribution-free guarantee. The V4.41 adapter uses it pairwise, with Bonferroni allocation across all exported endpoints. It does not call the package's SMCS wrapper for CRPS, because the documented SMCS score choices are bounded-score procedures and do not supply a CRPS finite-sample guarantee.

Workflow from a campaign checkpoint:

```bash
PYTHONPATH=src python scripts/export_seqcomp_pairs_v441.py \\
  --checkpoint results/campaign.checkpoint.json \\
  --output results/v441_seqcomp_pairs.csv

Rscript scripts/run_seqcomp_reference_v441.R \\
  results/v441_seqcomp_pairs.csv \\
  results/v441_seqcomp_reference.csv 0.05
```

The R script pins `seqcomp` 0.3.0, verifies pair alignment, complete campaigns and zero outer-fit failures, negates MEDUSA losses to respect `seqcomp`'s higher-is-better score orientation, and writes the confidence-sequence path for every endpoint. R execution is not claimed unless the adapter is actually run in an environment with the pinned package installed.

## 5. CLI workflows

Robust paired sensitivity report:

```bash
PYTHONPATH=src python scripts/robust_paired_comparison_v441.py \
  --checkpoint results/campaign/campaign.checkpoint.json \
  --config examples/v441_robust_paired_comparison.json \
  --output results/campaign/robust_paired_v441.json
```

Optional `seqcomp` export and R reference run:

```bash
PYTHONPATH=src python scripts/export_seqcomp_pairs_v441.py \
  --checkpoint results/campaign/campaign.checkpoint.json \
  --output results/campaign/seqcomp_pairs_v441.csv

Rscript scripts/run_seqcomp_reference_v441.R \
  results/campaign/seqcomp_pairs_v441.csv \
  results/campaign/seqcomp_reference_v441.csv 0.05
```

## 6. Validation

The Python robust module is tested for deterministic bootstrap results, exact median interval behavior, ties/small-sample handling, sign-test output, paired checkpoint summaries, failure/incomplete-campaign gates, aligned CSV export and input validation. The R adapter is source-reviewed but cannot be executed where `Rscript` is unavailable.

## 7. Scientific boundary

All V4.41 operations are synthetic-only. A small Monte Carlo interval describes simulation error; it does not establish biological truth, external validity, predictive validity or clinical utility. No patient-level analysis, diagnosis, treatment, clinical decision support or production evidence pooling is authorized. Live PostgreSQL and external R comparison remain pending when those services/runtimes are unavailable.

## 8. References

- Alasgarli A. `seqcomp`: Sequential Comparison of Probabilistic Forecasts, CRAN 0.3.0, published 2026-09-27. DOI: `10.32614/CRAN.package.seqcomp`.
- Choe YJ, Ramdas A. (2024). Comparing Sequential Forecasters. *Operations Research*, 72(4), 1368–1387. DOI: `10.1287/opre.2021.0792`.
- Howard SR, Ramdas A, McAuliffe J, Sekhon J. (2021). Time-uniform, nonparametric, nonasymptotic confidence sequences. *The Annals of Statistics*, 49(2), 1055–1080.
- Hodges JL, Lehmann EL. (1963). Estimates of location based on rank tests. *Annals of Mathematical Statistics*, 34(2), 598–611. DOI: `10.1214/aoms/1177704172`.
