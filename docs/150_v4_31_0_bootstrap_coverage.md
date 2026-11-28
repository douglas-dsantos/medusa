# MEDUSA V4.31.0 — Bootstrap Coverage & Small-Sample Calibration Pilot

## Purpose

V4.31.0 adds a repeated-sampling benchmark for the variance component `tau_squared` in the existing synthetic random-intercept / compound-symmetric sampling-error model. The benchmark asks whether confidence procedures include a known data-generating value across repeated simulated datasets.

## Coverage procedures

Three procedures are compared:

1. **Restricted-LR chi-square reference.** For each outer dataset, the restricted likelihood is evaluated at the known candidate `tau_squared`; the alternative estimates `tau_squared >= 0`. The LR statistic is compared with the asymptotic chi-square(1) cutoff. Acceptance at the true candidate is equivalent to coverage by the test-inverted set. No interval endpoints are calculated.
2. **Plug-in percentile bootstrap.** Each outer dataset is fitted, new data are generated from its fitted model, and the `tau_squared` estimator is refitted. Percentiles of these estimates define a percentile interval; the known truth is checked against its endpoints.
3. **Candidate-specific bootstrap LR test inversion.** For every outer dataset, bootstrap samples are generated under the candidate null `tau_squared = tau_squared_true`. The LR statistic is recomputed under the candidate and unrestricted alternative. The empirical candidate-specific quantile is used to decide whether the true candidate would be accepted by a test-inverted confidence set. This estimates coverage at the true candidate without pretending to construct the full inverted interval endpoints.

At `tau_squared = 0`, a 50:50 point-mass-at-zero / chi-square(1) cutoff is reported as a comparator. It is not treated as universally valid; boundary regularity conditions must hold.

## Controlled oracle-rho scope

This first coverage experiment **fixes `rho` at its known data-generating value**. This oracle-rho submodel isolates inference for `tau_squared` and makes the repeated bootstrap feasible within a bounded execution budget. It does not validate the full V4.28/V4.30 model that estimates both `tau_squared` and `rho`. Joint-nuisance coverage is a separate future validation target.

The study design holds moderator values and heterogeneous within-study standard errors fixed across repeated samples. It uses normal sampling errors, a study-level moderator, a random study intercept, and compound-symmetric within-study sampling-error covariance. Available study counts are 3, 5, 8, 10, 20 and 40.

## Configuration and resource guard

The optional profile-benchmark configuration accepts a nested `coverage_study` object. Example:

```json
{
  "coverage_study": {
    "study_counts": [3, 10],
    "true_tau_squared_values": [0.0, 0.2],
    "replications": 10,
    "bootstrap_replicates": 10,
    "confidence_levels": [90, 95],
    "true_rho": 0.35,
    "seed": 20261111
  }
}
```

The resource guard estimates model-fit units as:

`number_of_study_counts * number_of_true_tau_values * outer_replications * (1 + 2 * inner_bootstrap_replications)`

Requests exceeding 1,500 units are rejected. This avoids long synchronous API requests. The defaults are a small functional pilot (two study counts, two `tau_squared` values, 10 outer and 10 inner repetitions), not recommended final Monte Carlo settings.

## Pilot record

`results/v431_interval_coverage_pilot.json` contains a deterministic run with:

- study counts: 3 and 10;
- true `tau_squared`: 0.0 and 0.2;
- 10 outer repetitions per scenario;
- 10 inner bootstrap repetitions per outer sample;
- 90% and 95% levels;
- fixed `rho = 0.35`, seed `20261111`;
- 4 scenarios, 840 estimated fit units, zero outer-fit failures and zero inner-bootstrap failures.

The pilot coverage fractions are intentionally not interpreted as evidence of calibration. With only 10 outer replications, the maximum possible precision is poor; for a coverage estimate around 0.90, its Monte Carlo standard error is about 0.095. Ten bootstrap samples are also inadequate for reliable tail quantiles. The run confirms execution, deterministic configuration, reporting and failure accounting only.

## Limitations and next validation gates

- Run at least 1,000 outer replications per scenario and enough inner bootstrap replications to stabilize the required tail quantiles; report Monte Carlo SEs and quantile uncertainty.
- Compare the oracle-rho results with the full joint model that estimates `rho`; evaluate identifiability and boundary behavior before generalizing.
- Extend the design to unbalanced cluster sizes, alternate SE distributions, and misspecified covariance structures only after the base experiment is validated.
- Construct and validate full candidate-inverted bootstrap interval endpoints separately; V4.31 reports coverage at the known true candidate, not endpoint sets.
- Validate independently against a pinned statistical package/reference implementation when available.

Everything is synthetic. No real evidence, patient data, clinical inference, or production dependent-effect pooling is accepted or authorized.
