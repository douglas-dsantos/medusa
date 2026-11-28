# MEDUSA V4.29.0 — Boundary-Calibrated Variance Inference & Bootstrap Evaluation

## Scope

V4.29.0 extends the pinned, synthetic 24-study/72-effect compound-symmetry fixture. It adds a plug-in parametric bootstrap for REML variance/correlation estimates and a separate repeated-sampling stress experiment with true `tau_squared = 0`.

## Bootstrap

The bootstrap holds the observed standard errors and moderator design fixed, generates new outcomes from the fitted compound-symmetry/random-intercept model, refits REML, and reports percentile summaries for `tau_squared` and `rho`. The default is 20 replicates (configurable from 20 to 200) with an explicit seed.

This is a plug-in percentile bootstrap for estimator uncertainty. It does **not** calibrate the profile likelihood-ratio cutoff, establish nominal confidence-interval coverage, or solve nonregular inference at a variance-component boundary. Failed fits are counted; summaries are withheld when fewer than 80% of requested fits are valid (and at least 10).

## Boundary stress experiment

A second deterministic experiment generates 50 datasets under `tau_squared = 0` and fits the compound-symmetry REML model. It reports zero-boundary frequency, mean/median estimates, mean rho estimate, and fit/convergence failures. This is a stress diagnostic, not a calibrated coverage study or a formal test of a mixture-chi-square reference distribution.

## Validation and limits

- Existing profile-likelihood fixture remains pinned and synthetic-only.
- No clinical data or observed evidence are accepted by this module.
- No production pooling of dependent effects is authorized.
- No double bootstrap, parametric-bootstrap likelihood-ratio calibration, Q-profile interval, or finite-sample guarantee is claimed.
- External comparison with `metafor 5.2-1` and PostgreSQL integration remain environment-dependent and must be reported separately.
