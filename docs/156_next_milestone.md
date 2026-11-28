# Next milestone — MEDUSA V4.27.0

## Recommended title

**Covariance Parameter Estimation & Small-Cluster Bootstrap Validation Foundation**

## Proposed scope

1. Add a tightly bounded estimator for one within-study covariance parameter in synthetic multilevel designs, with explicit convergence diagnostics and boundary handling.
2. Compare oracle-known working covariance with estimated working covariance; preserve the distinction between true DGP parameters and analyst estimates.
3. Investigate wild-cluster bootstrap-t for a single pre-specified moderator coefficient, with a declared weight distribution, restricted null imposition, cluster count and replication budget.
4. Compare CR2/Satterthwaite, CR3 and bootstrap coverage, type-I error, power, bias, RMSE, convergence and interval width across few-cluster, unbalanced and high-leverage scenarios.
5. Execute the V4.26 CR2 fixture in R with `clubSandwich` 0.7.0. This is a progression gate, not an optional success claim.
6. Keep covariance estimation and bootstrap experimental and outside production synthesis until numerical references, simulation evidence and independent implementation validation pass.

## Progression gate

No method is promoted because it produces narrower intervals or higher rejection rates. Promotion requires external CR2 agreement, known-answer covariance fixtures, stable numerical behavior, explicit assumptions, controlled type-I error and coverage across pre-specified scenarios, reproducibility and a completed database/API regression.
