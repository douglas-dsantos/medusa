# MEDUSA V4.30.0 — Parametric Bootstrap LR Calibration & Null-Size Diagnostics

## Purpose

V4.30.0 adds a parametric-bootstrap calibration experiment for the likelihood-ratio (LR) test of the variance-component null hypothesis `tau_squared = 0` in the existing pinned synthetic model. This is distinct from the V4.29 plug-in percentile bootstrap, which summarized estimator variability.

## Model and algorithm

- Data remain the deterministic 24-study / 72-effect synthetic fixture, with a study random intercept and compound-symmetric sampling-error covariance.
- Fit the null model with `tau_squared` fixed at zero and estimate the nuisance sampling-error correlation `rho` by bounded one-dimensional REML profiling.
- Fit the alternative model with `tau_squared >= 0` and `rho` estimated.
- Compute the observed LR statistic as `max(0, 2 * (logLik_alt - logLik_null))`.
- Generate bootstrap datasets under the fitted null, holding study-level moderator values and within-study standard errors fixed.
- For each replicate, refit both null and alternative models and retain the LR statistic. Record failures and valid replicate counts.
- Report empirical 90%, 95%, and 99% LR quantiles, a plus-one upper-tail bootstrap p-value for the observed statistic, and Monte Carlo standard errors for rejection-rate diagnostics.
- Compare empirical null rejection rates at chi-square(1) cutoffs and, as a conditional theoretical comparator, 50:50 point-mass-at-zero / chi-square(1) mixture cutoffs.

## Configuration

`lr_bootstrap_replicates`: `0` disables the computationally intensive calibration (default); integer 20–200 enables it.

`lr_bootstrap_seed`: integer 0–2^32−1, default 20261110.

The enabled range is a functional pilot, not a precision Monte Carlo study. For stable tail quantiles or size assessment, substantially larger offline replication (typically at least 1,000 and often more) is needed, with Monte Carlo uncertainty reported. The calculation is opt-in because it refits two models per replicate and can be computationally expensive.

## Interpretation and limitations

1. Calibration is conditional on the fitted null nuisance parameter and this fixed synthetic design.
2. It calibrates the test at `tau_squared = 0` only. It does not invert candidate-specific tests, construct a bootstrap confidence interval, or establish confidence-interval coverage.
3. The 50:50 mixture reference is not automatically valid in every model. Its use requires suitable boundary regularity and identifiable nuisance parameters; these assumptions need a dedicated mathematical assessment for the model.
4. The plug-in null and finite replication count introduce uncertainty. A small bootstrap sample can yield unstable 99% quantiles and coarse empirical rejection rates.
5. A bootstrap p-value of `1/(B+1)` can occur with no exceedances; it is not evidence that the true tail probability is exactly that value.
6. Optimizer nonconvergence and simulation failures are reported; inadequate valid replicates suppress the critical-value summary.
7. This experiment is not external validation against `metafor`, not validation on observed evidence, and not biological or clinical validation.

## Scope boundary

The existing profile intervals continue to use asymptotic chi-square(1) cutoffs. The new bootstrap does not replace them with calibrated intervals. A future coverage study must evaluate candidate-specific interval procedures across repeated synthetic datasets and report coverage Monte Carlo SE, interval width, convergence failures, and boundary behavior. No production pooling, patient data, diagnosis, prognosis, treatment, or clinical decision use is authorized.
