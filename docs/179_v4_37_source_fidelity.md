# MEDUSA V4.37.0 — Source alignment and replication limits

## Public reference implementation

The V4.37 data generator was aligned against the authors' public repository:

- `Sim_Cont_Many.R`: https://github.com/peter-matrai/Sim_Matrai/blob/main/Sim_Cont_Many.R
- `Base_parameters.R`: https://github.com/peter-matrai/Sim_Matrai/blob/main/Base_parameters.R

The implementation follows the source's two-arm design: total study size is split equally; each arm's sample variance is generated as population variance times a chi-square draw divided by its degrees of freedom; observed SE squared is the sum of arm sample variance divided by arm sample size; the outcome estimate is generated using the theoretical population sampling variance.

The mixed design repeats the fixed sequence `50, 100, 500`. It is not sampled randomly. The source defaults are within-arm population variance 10, K in `3, 4, 5, 7, 10, 15, 20, 30, 100`, total N in `30, 50, 100, 200, 500, 1000, 2000` plus the mixed design, and tau-squared in `0.1, 0.2, 0.3, 0.5, 1, 2, 5`.

## Random-effects distributions

The implementation matches the six source distribution families:

1. Normal.
2. Skew-normal with standardized skewness 0.50.
3. Skew-normal with standardized skewness 0.75.
4. Skew-normal with standardized skewness 0.99.
5. Uniform with mean `mu` and variance `tau^2`.
6. Equal-weight bimodal normal mixture from `EnvStats::rnormMix`: means `mu - 0.8*tau` and `mu + 0.8*tau`; component variances `tau^2/5` and `0.52*tau^2`; mixture weights `0.5` and `0.5`. Its overall mean is `mu` and variance is `tau^2`.

The bimodal component variances can be checked algebraically: within-component variance contributes `0.5*(0.2+0.52)*tau^2 = 0.36*tau^2`; between-component variance contributes `0.64*tau^2`; total variance is `tau^2`.

Student-t(3), Student-t(5) and contaminated-normal distributions are additional MEDUSA stress tests, not part of the six-family article factorial.

## What is and is not reproduced

The full article factorial has `9 x 8 x 7 x 6 = 3,024` scenarios. The included 72-scenario configuration is a selected subset. The article's outer replication budgets vary by method (5,000 for conventional methods and 1,000 for the NNF bootstrap in the published simulation), whereas the current campaign config uses one common outer count. Inner bootstrap draw settings are also configurable and must be matched before claiming a full computational reproduction.

Therefore, V4.37 now has source-aligned data generation and distribution parameterization, but this release does not claim a full exact reproduction of the full article simulation study.

## Predictive-method references

The R adapter uses `pimeta` for NNF bootstrap, HTS and Partlett–Riley/HKSJ, plus `metafor` for REML/HKSJ Riley prediction intervals. `cdmeta` is retained as a related confidence-distribution predictive comparator, not a direct numerical equivalence test for MEDUSA PCD-full: its conditional mean draw differs, and its default tau-squared draws use `pimeta`.

The R adapter was not executed in this environment because `Rscript` was not installed. No independent numerical concordance is claimed.

## Restrictions

All fixtures and simulations are synthetic. No patient/clinical data, diagnosis, prognosis, treatment decision support, or production evidence pooling are authorized.
