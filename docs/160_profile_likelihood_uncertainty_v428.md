# MEDUSA V4.28.0 — Profile Likelihood Uncertainty & Covariance Structure Diagnostics

## Purpose

V4.28.0 adds a bounded profile-likelihood laboratory for the pinned synthetic 24-study / 72-effect dataset introduced in V4.27.0. The covariance model is

\[
V_g = D_g R_g(\rho) D_g + \tau^2 J_g,
\]

where `D_g` contains known within-study standard errors, `R_g(rho)` is a compound-symmetric sampling-error correlation matrix, and `tau_squared` is the variance of a study-level random intercept. The model also contains an intercept and one standardized study-level moderator.

The implementation profiles the restricted log-likelihood over `tau_squared` and `rho`, optimizing the other parameter at each point. It then inverts the likelihood-ratio statistic using the asymptotic chi-square(1) cutoff for the configured confidence level. A coarse two-dimensional likelihood grid supplements the one-dimensional profiles.

## Implemented diagnostics

- Profile-likelihood intervals for `tau_squared` and `rho`.
- Profile curves containing the evaluated parameter values and restricted log-likelihoods.
- Boundary truncation flags for the admissible lower / upper parameter bounds.
- Approximate local-peak counts and disconnected likelihood-support component counts.
- A flat-profile screen based on the share of the displayed grid inside the likelihood-ratio support.
- A coarse 2D likelihood surface screen for near-optimal cells and a possible tau/rho ridge.
- A comparison between the nested profile maximum and the V4.27 optimizer maximum.

The fixed fixture reproduced these V4.27 REML estimates to numerical tolerance: `tau_squared` approximately 0.345133 and `rho` approximately 0.426563. Its 95% asymptotic profile-likelihood intervals are approximately 0.151766–0.779448 for `tau_squared` and 0.082219–0.626116 for `rho`. These estimates and limits are specific to the synthetic fixture.

## Inferential caveats

The chi-square(1) likelihood-ratio cutoff is asymptotic. It is not guaranteed to provide nominal coverage with few independent studies, at a variance-component boundary, under weak identifiability, or under covariance misspecification. No parametric bootstrap, double bootstrap, Q-profile interval, boundary-calibrated mixture distribution, or finite-sample coverage guarantee is implemented. A lower confidence limit of zero for `tau_squared` is a boundary result, not proof that heterogeneity is absent.

A flat profile, disconnected support, a boundary-truncated interval, a high likelihood ridge, or disagreement with the original optimizer is a diagnostic warning. The 2D grid is only a screening device; it is not a formal proof of global optimality, identifiability, or absence of confounding.

## Covariance structure restrictions

Only compound symmetry for within-study sampling-error covariance plus one study random intercept is profiled. No AR(1) alternative was added: the pinned fixture has no defensible ordered within-study index. In a real evidence synthesis, the sampling-error covariance should be derived from the study design, overlap and effect-size formulae whenever possible. The `rho` parameter here is not the correlation of the true random effects.

AICc-based covariance structure selection remains exploratory and is not automatically used in synthesis. The benchmark accepts only a fixed synthetic fixture configuration; it does not accept evidence packages, patient-level records or real clinical data.

## External reference target

The external check is pinned to `metafor 5.2-1`. The included R script fits the same synthetic observation fixture with `rma.mv`, constructs the compound-symmetric sampling covariance matrix, and compares profile curves and interval endpoints. It must be executed in an R environment with exactly the pinned package version before external equivalence can be claimed.

References:

- `metafor::profile` documentation: <https://wviechtb.github.io/metafor/reference/profile.html>. The function fixes a parameter and re-maximizes the restricted likelihood over the remaining parameters.
- `metafor::rma.mv` documentation: <https://wviechtb.github.io/metafor/reference/rma.mv.html>. Supports multivariate/multilevel models with sampling variance-covariance matrices, random-effects structures and REML.
- `metafor` recommended practices: <https://wviechtb.github.io/metafor/reference/misc-recs.html>. Advises checking profile likelihoods for flatness and possible non-identifiability of variance/correlation components.
- `metafor` 5.2-1 CRAN reference manual (published 2026-09-15): <https://stat.ethz.ch/CRAN/web/packages/metafor/refman/metafor.html>.
