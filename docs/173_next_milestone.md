# Next milestone — MEDUSA V4.36.0

## Distribution-aware and replication-grade predictive validation

1. Execute the independent `pimeta` and `edgemeta` R comparators using the V4.34/V4.35 fixed synthetic fixtures; record package versions and compare intermediate quantities as well as interval endpoints.
2. Expand Monte Carlo campaigns to at least 1,000 outer replications per predeclared scenario, with adaptive internal predictive draws and separate outer/inner Monte Carlo precision targets.
3. Add log-normal shifted/standardized, unequal-weight contamination and asymmetric heavy-tail random-effects DGPs, with independently verified CDF and quantile functions.
4. Add calibration plots or machine-readable calibration bins for predictive quantiles, alongside mean/median conditional coverage distributions and CRPS.
5. Add a proper energy score only if multivariate predictive distributions are introduced; do not use it as a surrogate for univariate CRPS.
6. Improve checkpoint compactness with streaming summaries while preserving a reproducible audit trail, seed derivation and failure records.
7. Evaluate balanced and strongly unbalanced standard-error designs over K=3, 4, 5, 7, 10, 15, 20, 30 and 50, including boundary and positive heterogeneity.

External software agreement, simulation calibration and biological validity remain separate claims. No clinical use or production pooling is enabled by successful simulation or external software agreement.
