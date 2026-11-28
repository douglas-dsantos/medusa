# Next milestone — MEDUSA V4.26.0

## Recommended title

**Multilevel Dependence Models & External CR2 Validation Foundation**

## Proposed scope

1. Execute the supplied CR2 fixture against R `clubSandwich` and document exact numerical comparisons, including target covariance and weights.
2. Extend the synthetic model from an intercept-only common mean to a pre-specified moderator with one coefficient, then cautiously evaluate multi-parameter contrasts.
3. Compare CR2/Satterthwaite against CR1-style corrections and wild-cluster bootstrap where appropriate.
4. Distinguish sampling-error covariance from between-study random-effect covariance using an explicit multilevel structure.
5. Test sensitivity to estimated versus oracle-known covariance parameters.
6. Keep all methods outside production synthesis until independent references, known-answer fixtures and small-cluster operating characteristics are satisfactory.

## Gate for progression

No method is promoted because it produces narrower intervals or more significant results. Promotion requires a correctly stated estimand, independent study-cluster definition, covariance assumptions, small-sample operating-characteristic evidence, numerical reference agreement, documented convergence failures and a validated implementation in an independent statistical environment.
