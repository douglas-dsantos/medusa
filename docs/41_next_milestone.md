# Next milestone — MEDUSA V3.3.3

V3.3.2 completes the initial Visit Registry, controlled missingness data contract, within-person estimand, optional population-average mixed model, and first synthetic robustness suite. The next milestone should validate the analytical workflow rather than add another biological score.

## Proposed scope

1. Add reproducible, non-clinical trajectory visualization with uncertainty and raw observations displayed together.
2. Add analysis-plan objects that freeze variable selection, estimand, time origin, model type, inclusion rules, visit windows, covariates, and missingness assumptions before execution.
3. Add model comparison and residual-dependence checks only when the cohort structure and sample size support them.
4. Extend simulation grids for random-slope variance, heavy-tailed errors, unequal visit intensity, informative dropout, censoring, and method drift.
5. Add formal power/sample-size planning utilities only after selecting estimands, variance components, and a target precision/power criterion.
6. Run migration and trigger tests against a real PostgreSQL service and benchmark realistic synthetic data volumes.
7. Obtain independent statistical review of the mixed-effects model implementation and report semantics.

## Explicitly deferred

- Between-person contrasts and future prediction until their target variables, covariates, and validation designs are specified.
- Treatment/exposure registry until a study-specific longitudinal exposure contract and governance model are defined.
- Mechanistic ODE/digital-twin fitting until identifiability, sensitivity, and parameter-uncertainty requirements are implementable.
- Any biological-age, organ-age, rejuvenation, clinical monitoring, or treatment-effect score.
