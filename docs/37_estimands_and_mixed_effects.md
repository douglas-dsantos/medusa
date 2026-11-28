# V3.3.2 — Longitudinal Estimands and Models

## Why estimands are separated

A statistical model should answer a defined question. A participant-level slope distribution and a population-level fixed time coefficient are not interchangeable. The API therefore records the selected estimand and model type in every longitudinal report.

## Implemented estimand: within-person change

Default parameters:

- `estimand = within_person_change`
- `model_type = individual_ols`

For participant `i` and variable `v`, a linear model is fit on elapsed calendar days:

\[
Y_{ij} = \alpha_i + \beta_i t_{ij} + \epsilon_{ij}
\]

The cohort summary describes the distribution of participant-specific `βᵢ` values. Each participant contributes at most one slope per variable. This is a distribution of recorded variable trends, not a biological-aging rate and not a treatment-effect estimator.

## Implemented estimand: population-average change

The optional Gaussian linear mixed-effects models estimate a fixed time coefficient while representing participant clustering through random effects. Supported structures:

- `mixed_effects_random_intercept`;
- `mixed_effects_random_intercept_slope`.

The second structure allows participant-specific random time slopes. Mixed-effects models are run only when there are at least five participants with three or more observations. The threshold is an engineering guardrail, not a formal sample-size or power calculation.

A model result is reportable only when the optimizer converges and the fixed slope and standard error are finite. When convergence fails, MEDUSA reports `not_converged` and suppresses the fixed coefficient.

The fit uses restricted maximum likelihood (REML) with L-BFGS. The implementation does not select covariance structures, compare information criteria, adjust residual serial correlation, or establish that a Gaussian identity-link model is appropriate for a given outcome. These remain statistical design and review tasks.

## Not implemented: between-person differences

A between-person contrast is not the same as within-person time change. It requires explicit covariates or group definitions, a target population, an outcome scale, and confounding/selection assumptions. The current dataset contract does not define this analysis as a separate engine mode.

## Not implemented: prediction

Prediction requires a future target and horizon, a time-aware validation split that prevents participant leakage, calibration and prediction-interval assessment, and a defined use context. V3.3.2 does not forecast measurements.

## Mathematical and biological limits

A fitted time coefficient depends on the selected linear model and input data. It is not a causal effect and does not identify a mechanism. Parameter identifiability and sensitivity analysis would be prerequisites before advancing to mechanistic ODE or systems-dynamics models.
