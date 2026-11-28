# Next milestone after MEDUSA V4.22.0

## Proposed V4.23.0 — Simulation-Based Statistical Verification & Cross-Implementation Validation

Before extending to dependent effects or more complex estimands, validate the current univariate methods under controlled data-generating conditions:

1. Monte Carlo fixtures across small and moderate study counts, balanced and imbalanced within-study precision, and zero / low / moderate heterogeneity.
2. Empirical bias and mean squared error of DL, REML and Paule-Mandel tau-squared estimators.
3. Type-I error and confidence-interval coverage for normal Wald, HKSJ and modified HKSJ.
4. Prediction-interval coverage and width diagnostics, especially near the five-study threshold.
5. Independent comparison with `metafor` / `meta` R implementations and statsmodels where comparable methods exist.
6. Fixed seeds, simulation design digests, software versions and immutable result records.
7. Clear pass/fail criteria defined before running the simulations.

Do not enable automated analysis of dependent effects until within-study covariance construction and robust or multilevel inference are methodologically specified and independently validated.
