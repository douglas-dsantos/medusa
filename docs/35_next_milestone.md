# Historical milestone plan — MEDUSA V3.3.2

This was the proposed work plan immediately after V3.3.1. It has been implemented in V3.3.2. The current next milestone is documented in `docs/41_next_milestone.md`.

# Next milestone — MEDUSA V3.3.2: Longitudinal Statistical Foundation

The next milestone should not immediately add a complex dynamic model. First define the estimands and longitudinal study data contract.

## Proposed work

1. Add visit metadata: planned visit, actual visit, visit window, reason for missingness, measurement-method version, and intervention/exposure status when relevant and authorized.
2. Define analysis plans: within-person change, between-person differences, population-average trajectory, and prediction of future observations must be separate questions.
3. Add descriptive trajectory plots and baseline-to-follow-up summaries with no universal directionality.
4. Evaluate participant-level bootstrap and OLS assumptions against simulations with irregular visits, noise, outliers, serial correlation, and nonlinear trajectories.
5. Prototype mixed-effects models only after selecting a clear estimand, sample-size plan, outcome distribution, and missing-data assumptions.
6. Add sensitivity analyses for missingness and informative dropout; do not treat an absent row as a zero or as an unchanged value.
7. For future dynamic mechanistic models, require structural/practical identifiability, sensitivity analysis, and parameter-uncertainty reports before fitting and interpretation.

## Non-goals

- No biological-age or rejuvenation score.
- No automated treatment-effect claim.
- No human data ingestion in the prototype.
- No causal inference from a simple slope.
