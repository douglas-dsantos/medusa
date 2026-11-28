# Next milestone after MEDUSA V4.23.0

## Recommended: MEDUSA V4.24.0 — Robustness Scenarios & Dependence-Aware Simulation Design

The next milestone should extend the simulation design, not immediately expand clinical or production pooling methods.

Candidate work, in order:

1. Add explicitly labelled stress scenarios for skewed sampling errors, outliers and non-normal true effects; preserve the normal-normal scenario as the baseline.
2. Add data-generating structures for shared controls and correlated multi-arm contrasts with analytically specified covariance matrices.
3. Compare the current one-effect-per-study restriction with a research-only generalized least-squares reference implementation on synthetic fixtures.
4. Measure coverage, bias, RMSE, convergence and interval width across scenarios, including Monte Carlo uncertainty.
5. Compare results against an independent implementation and maintain known-answer fixtures before changing any production method.

Do not remove the production guard against dependent effects in V4.22.0/V4.23.0 merely because a dependence simulation is implemented. Simulation of a covariance structure and a validated method for applying that structure to evidence records are separate milestones.
