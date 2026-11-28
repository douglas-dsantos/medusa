# Next milestone — MEDUSA V4.29.0

## Proposed release

**V4.29.0 — Boundary-Calibrated Variance Inference & Profile Bootstrap Evaluation**

## Proposed scope

1. Build reproducible Monte Carlo scenarios for `tau_squared` and `rho` intervals across study counts, unequal cluster sizes, standard-error heterogeneity and boundary-generating cases.
2. Estimate empirical coverage, type-I error, interval width, convergence, boundary frequency and Monte Carlo standard errors.
3. Compare the current asymptotic profile-likelihood interval with parametric-bootstrap calibration and, where assumptions justify it, boundary-mixture likelihood-ratio reference distributions.
4. Investigate profile-grid adaptivity and multiple-optimum diagnostics under weak identifiability.
5. Execute the pinned `metafor 5.2-1` validation script in an R-enabled environment and compare profile curves and endpoints.
6. Keep alternative covariance structures out of scope until a fixture contains a scientifically justified ordering or other design information.

## Guardrails

- Do not describe chi-square(1) profile intervals as finite-sample exact.
- Do not claim a boundary-mixture cutoff is universally valid; assess regularity conditions and nuisance-parameter identifiability.
- Do not select covariance structures automatically for evidence synthesis based on AICc.
- Do not estimate sampling-error correlations from observed data when design-based covariance derivation is available but has not been completed.
- No observed evidence packages, clinical records or patient data enter the synthetic benchmark endpoint.
- External package and PostgreSQL checks must be run and reported separately; neither is implied by Python/SQLite tests.
