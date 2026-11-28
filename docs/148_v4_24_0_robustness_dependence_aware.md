# MEDUSA V4.24.0 — Robustness Scenarios & Dependence-Aware Simulation Design

## Purpose and boundary

V4.24.0 extends the V4.23.0 synthetic Monte Carlo framework. It does not change the production evidence-synthesis estimator and does not authorize automatic pooling of dependent results. Every run uses explicitly declared synthetic data-generating assumptions and is persisted as an immutable, digest-bound benchmark record.

## Data-generating process

For study `i` and contrast `j`, the simulation uses:

`y_ij = mu + u_ij + e_ij`

- `mu` is the known grand mean.
- `u_ij` is a zero-mean, unit-variance standardized marginal multiplied by `sqrt(tau_squared)`.
- `e_i` is a study-level sampling-error vector with a known covariance matrix.

For an independent one-contrast design, `S_i = [SE_i^2]`.

For a synthetic shared-control two-contrast design:

`S_i = [[SE_i1^2, rho * SE_i1 * SE_i2], [rho * SE_i1 * SE_i2, SE_i2^2]]`

By explicit design, the random effects `u_ij` are independent across contrasts. Therefore the known marginal covariance block supplied to GLS is `V_i = S_i + tau_squared * I`. The shared-control correlation `rho` is a user-declared simulation parameter. MEDUSA does not infer it from sample sizes, participant counts, or clinical records.

## Marginal distributions

True-effect marginals support:

- `normal`;
- `student_t`, standardized to unit variance and requiring degrees of freedom greater than two;
- `skew_normal`, centered and standardized to unit variance;
- `contaminated_normal`, a variance-standardized mixture with an explicit contamination probability.

Sampling-error marginals support `normal`, variance-standardized `student_t`, and a variance-standardized contaminated-normal scale mixture. For shared-control designs, the two-dimensional sampling vector uses a shared scale mixture so its declared covariance is preserved.

The simulation's non-normal configurations are stress scenarios, not claims that any particular biological outcome follows one of these distributions.

## Estimators compared

1. `naive_independence`: inverse marginal-variance weighting using only the diagonal of each covariance block. Its nominal variance intentionally ignores the off-diagonal covariance.
2. `gls_known_covariance`: generalized least squares using each full, known covariance block.

For the GLS estimator:

`mu_hat = (1' V^-1 1)^-1 1' V^-1 y`

`SE(mu_hat) = sqrt((1' V^-1 1)^-1)`

The current GLS simulation is an oracle benchmark: the data-generating `tau_squared` and covariance parameters are supplied to the estimator. It validates the consequences of using versus ignoring a known dependence structure; it does not estimate unknown covariance or heterogeneity from real studies.

## Reported operating characteristics

- bias and Monte Carlo standard error of bias;
- root mean squared error;
- empirical standard deviation;
- nominal 95% normal-z interval coverage and its Monte Carlo standard error;
- mean interval width;
- valid replication rate and numerical failures;
- covariance block example, minimum observed eigenvalue, and maximum observed condition number.

All covariance blocks are checked with Cholesky decomposition. The configuration bounds cap the total number of generated contrasts per benchmark.

## API and persistence

- `POST /biological-network/evidence-synthesis/robustness-benchmarks`
- `GET /biological-network/evidence-synthesis/robustness-benchmarks/{benchmark_id}`
- Storage: `biological_evidence_synthesis_robustness_benchmarks`
- Migration: `0035_dependence_aware_robustness`
- Method version: `1.0.0`

Creation requires `curator` or `admin`; retrieval permits `viewer`, `researcher`, `curator`, or `admin`. Benchmark records are append-only and digest-bound. A fixed GLS fixture is compared against `statsmodels.GLS` when the optional dependency is installed, treating the supplied covariance scale as known (`scale=1`).

## Scientific limitations

- Only one synthetic shared-control pattern with two contrasts is represented in this release.
- The correlation is supplied as a known parameter; its estimation and uncertainty are not represented.
- Random effects are independent across contrasts within a study; correlated true effects and shared study-level random intercepts are not represented.
- The GLS comparator is given the true `tau_squared`, which is not available in real evidence synthesis.
- Normal-z intervals are exactly calibrated only under the corresponding Gaussian known-covariance conditions; non-normal coverage is an empirical stress test.
- The framework does not yet implement robust variance estimation (RVE), CR2/CR3 small-sample corrections, multilevel covariance estimation, network meta-analysis, or multi-arm production pooling.
- No missingness, selective reporting, outcome selection, unit conversion, imputation, or clinical data are generated.
- Agreement with an independent implementation on one fixed numerical fixture is not broad equivalence validation.
- Simulation performance is not biological, clinical, causal, therapeutic, or rejuvenation validation. Not for diagnosis, prognosis, treatment, or clinical decisions.

## Methodological grounding

Cochrane guidance warns that multi-arm studies sharing a comparator can create correlated contrasts and double counting if handled as independent comparisons. It recommends approaches that avoid reusing participants, including appropriate combination of groups or multi-treatment methods, with design-specific judgment. See the [Cochrane Handbook, Chapter 23](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-23) and [Chapter 6](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-06).

Robust variance estimation is a separate family of methods for dependent effect sizes. Small-sample tests and intervals can be poorly calibrated without appropriate corrections; see Tipton and Pustejovsky (2015), [DOI 10.3102/1076998615606099](https://doi.org/10.3102/1076998615606099). These procedures are not implemented by V4.24.0.
