# Next milestone — V4.22.0

Recommended focus: **Small-Sample Random-Effects Inference & Alternative Tau-Squared Estimators**.

Before expanding supported effect measures, compare and test REML and Paule-Mandel estimators, implement a documented Hartung-Knapp-type interval with safeguards for zero heterogeneity and very small k, and add prediction-interval decisions only after validating their assumptions. Add fixtures with known reference outputs and differential comparisons against an independently validated implementation such as `metafor` or RevMan algorithms. Do not choose methods based only on an observed Q-test p-value.

Shared-control and dependent-effect corrections should remain excluded until covariance requirements, design-specific data, and independently validated fixtures are specified.
