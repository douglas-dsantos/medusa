# Next milestone — MEDUSA V4.28.0

## Proposed title

**Profile Likelihood Uncertainty & Covariance Structure Diagnostics**

## Proposed scope

1. Profile-likelihood intervals for `tau_squared` and `rho`, with boundary-aware interpretation.
2. Profile plots and diagnostics for flat likelihoods, multiple optima and parameter confounding.
3. Sensitivity of variance-component estimates to cluster count, cluster-size imbalance and standard-error heterogeneity.
4. A second covariance candidate only after a defensible design interpretation (for example, AR(1) only when outcome ordering is meaningful).
5. External execution of the pinned `metafor 5.2-1` fixture and PostgreSQL validation.
6. More Monte Carlo operating-characteristic tests for bias, RMSE, boundary frequency, convergence and model-selection stability.

## Guardrail

Do not promote estimated `rho`, AICc-selected covariance structures, or variance-component estimates into production synthesis without design-based covariance derivation, external statistical validation and explicit analyst adjudication. AICc model choice is not proof of the data-generating structure.
