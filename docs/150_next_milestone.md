# Next milestone — MEDUSA V4.25.0

## Dependence-Aware Inference & Covariance Uncertainty Foundation

V4.24.0 evaluates a restricted two-contrast shared-control scenario with a known covariance matrix and known `tau_squared`. The next release should investigate the harder case: covariance and heterogeneity are not known exactly.

Proposed scope:

1. Add synthetic covariance misspecification scenarios, including supplied correlation lower/higher than the true correlation.
2. Compare GLS under correctly specified, underestimated, overestimated and independence-assumed covariance.
3. Investigate multilevel random-effects structures in which effects share study-level components.
4. Evaluate robust variance estimation and small-sample corrections as separate methods, including CR2-style corrections and degrees-of-freedom behavior.
5. Add reference fixtures against independent, documented implementations where model and covariance conventions can be matched.
6. Report Type I error, coverage, bias, RMSE, interval width, convergence, and effective degrees of freedom.

Do not activate production pooling of dependent effects until the estimand, covariance source, small-sample correction, missing-correlation policy and validation thresholds are pre-specified. Unknown correlation must not silently be replaced by independence or by a guessed value.

Methodological reference points include the Cochrane Handbook Chapters 6 and 23, Tipton (2015; DOI 10.3102/1076998615606099), and Tipton (2013; DOI 10.1002/jrsm.1070). These references motivate further validation; they do not by themselves select one universally correct method for MEDUSA.
