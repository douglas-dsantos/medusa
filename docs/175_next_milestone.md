# Next MEDUSA milestone — V4.37.0

Recommended: **Independent Reference Replication & Design-Variable Simulation**.

1. Add study-level design variables that reproduce the two-arm mean-difference setup from Mátrai et al. (sample-size patterns and estimated within-study variances), rather than relying only on fixed known SEs.
2. Execute R reference comparisons when R/Rscript is available: `pimeta` for Nagashima and HTS methods, plus independent code for Wang–Lee and `edgemeta` for PCD.
3. Add reference fixtures with predeclared numerical tolerances and explicit estimator/method-version metadata.
4. Expand Monte Carlo replication while calculating Monte Carlo standard errors for coverage, conditional-coverage quantiles, CRPS differences and PIT-bin frequencies.
5. Explore PIT calibration conditional on K, heterogeneity, study precision and DGP; do not infer conditional reliability from a marginal histogram.
6. Add missing-data and unbalanced precision patterns as separate stress scenarios, not as silent changes to the current DGP.

Do not promote any method based on the V4.36 pilot. Preserve synthetic-only restrictions and keep correlated/multilevel evidence outside this independent-study prediction laboratory.
