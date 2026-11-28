# MEDUSA V4.32.0 — Joint-Nuisance Bootstrap Confidence-Set Inversion

## Objective

V4.32 extends the V4.31 synthetic coverage experiment beyond the oracle-rho simplification. The compound-symmetric within-study sampling-error correlation `rho` is now estimated as a nuisance parameter under each constrained candidate value of `tau_squared` and in the unrestricted alternative.

## Statistical procedure

For each generated outer dataset:

1. Fit the unrestricted REML model with `tau_squared >= 0` and `rho` estimated jointly.
2. For every candidate `tau_squared` on a declared finite grid, maximize the restricted REML likelihood over `rho` while holding that candidate fixed.
3. Compute the restricted likelihood-ratio statistic against the unrestricted joint fit.
4. Generate parametric bootstrap samples under the candidate-constrained fit, including its plug-in estimates of `rho` and fixed effects.
5. Refit both the candidate-constrained and unrestricted models in each bootstrap sample and calculate the candidate-specific LR reference distribution.
6. Accept or reject each candidate using the empirical LR quantile. Accepted grid values form a finite-grid confidence set; separate accepted runs are retained as disconnected components.

A second comparator generates samples from the unrestricted joint plug-in fit, re-estimates both `tau_squared` and `rho`, and forms percentile intervals for `tau_squared`. A third comparator uses profile-LR cutoffs: chi-square(1) for interior candidates and the conditional one-component 50:50 chi-square mixture reference at the zero boundary.

## API configuration

The existing profile-likelihood benchmark accepts this optional nested configuration:

```json
{
  "coverage_study": {
    "rho_handling": "joint_estimated",
    "study_counts": [3],
    "true_tau_squared_values": [0.0],
    "candidate_tau_grid": [0.0, 0.2, 0.4],
    "replications": 10,
    "bootstrap_replicates": 10,
    "confidence_levels": [90, 95],
    "effects_per_study": 3,
    "true_rho": 0.35,
    "seed": 43211
  }
}
```

The data-generating truth values are automatically added to the candidate grid if they are absent, so test-inversion coverage is evaluated at the exact truth. `candidate_tau_grid` supports 1–9 non-negative values. The synchronous compute budget is limited to 1,600 estimated model-fit operations. The default grid is intentionally small; users should refine it for endpoint resolution.

## Interpretation

- `candidate_specific_bootstrap_lr_test_inversion` is a plug-in parametric bootstrap test inversion with `rho` re-estimated under every candidate null. Its nuisance parameter is estimated, not eliminated; exact finite-sample coverage is not guaranteed.
- `grid_approximated_confidence_sets` reports the accepted grid values as components. Endpoints are grid points, not interpolated or continuously optimized confidence limits. Candidates without sufficient valid bootstrap fits are omitted and explicitly marked invalid, not counted as rejected.
- `joint_plugin_percentile_interval` is a percentile-bootstrap comparator and may be biased near the variance-component boundary.
- At `tau_squared = 0`, the 50:50 mixture reference is a comparator relying on the usual single variance-component boundary regularity conditions. Its use is not a guarantee for weakly identified or boundary-degenerate covariance settings.
- Coverage Monte Carlo SE describes outer Monte Carlo variability only. It does not include finite-inner-bootstrap uncertainty.

## Scope and restrictions

The benchmark uses synthetic normal outcomes, fixed heterogeneous standard errors, a study-level moderator, a study random intercept, and compound-symmetric within-study sampling-error covariance. No patient records or observed evidence are accepted. It does not authorize clinical inference, treatment decisions, or production dependent-effect pooling. PostgreSQL live validation and independent external validation against `metafor` are still pending.
