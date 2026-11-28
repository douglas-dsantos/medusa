# MEDUSA V4.25.0 — Dependence-Aware Inference & Covariance Uncertainty

## Purpose

V4.25.0 adds a synthetic methods-lab benchmark for an intercept-only weighted GLS estimand with multiple effect-size records nested within independent study clusters. It studies sensitivity to a misspecified working covariance and compares model-based intervals with CR0, a narrowly defined CR1-G correction, and CR2 with a scalar Satterthwaite approximation.

This is not a general RVE/meta-regression engine. It does not estimate unknown within-study covariance from evidence, does not handle moderators or multiple regression coefficients, and does not authorize production pooling.

## Data-generating process

For study cluster `g`, repeated effect records are generated as:

\[
y_{gj}=\mu+u_g+\epsilon_{gj}, \qquad u_g\sim (0,\tau^2)
\]

The sampling errors have declared standard errors and exchangeable correlation `rho_true`. The true covariance block is:

\[
V_g^{true}=\tau^2\mathbf 1\mathbf 1^T+D_gR(\rho_{true})D_g.
\]

The analyst supplies a separate working covariance:

\[
V_g^{work}=\tau^2_{work}\mathbf 1\mathbf 1^T+D_gR(\rho_{work})D_g.
\]

The mismatch between `rho_true` and `rho_work`, and between `tau_squared_true` and `tau_squared_work`, is recorded explicitly. Each study is an independent cluster; rows within a cluster are not treated as independent units for sandwich inference.

## Estimator and variance estimators

The working GLS fit is whitened with the Cholesky factors of the declared working covariance, producing `z` and `x` under an identity working target. The coefficient is the intercept-only GLS estimate.

- **Working-model variance:** inverse working information. It is included as a diagnostic and can be severely anti-conservative when the working covariance is wrong.
- **CR0:** uncorrected cluster sandwich.
- **CR1-G:** CR0 variance multiplied by `G/(G-1)`. This is an explicitly named benchmark correction, not a claim to cover every CR1 convention in statistical software.
- **CR2:** bias-reduced linearization for the scalar intercept-only whitened model, with cluster adjustment `A_g=(I-H_gg)^(-1/2)`. The scalar Satterthwaite degrees of freedom are calculated from the quadratic-form approximation `tr(P)^2 / tr(P^2)`.

CR0 and CR1-G intervals use a t reference with `G-1` degrees of freedom. CR2 uses its computed scalar Satterthwaite degrees of freedom. These are declared operating-characteristic comparators, not universally recommended inference settings.

## Boundaries and limitations

1. CR2 is implemented only for an intercept-only model after GLS whitening with an identity target covariance. It is not claimed to be fully equivalent to `clubSandwich` across all model classes.
2. The Satterthwaite approximation is tied to the stated quadratic-form / working Gaussian derivation. Non-normal and covariance-misspecified DGPs are stress tests; nominal coverage is not guaranteed.
3. There is no regression moderator, multi-parameter contrast, cluster-level covariate or omnibus test.
4. The working covariance is specified by the benchmark user; the module does not estimate unknown covariance parameters.
5. No dependence correction or automatic pooling is introduced into the evidence-synthesis production path.
6. All results are synthetic and cannot establish biological, clinical, causal or therapeutic validity.

## API

- `POST /biological-network/evidence-synthesis/dependence-inference-benchmarks`
- `GET /biological-network/evidence-synthesis/dependence-inference-benchmarks/{benchmark_id}`

Creation requires `curator` or `admin`; retrieval permits `viewer`, `researcher`, `curator` or `admin`. Each benchmark is stored in an append-only table with canonical digest, parameters, software versions, results, actor and timestamp.

Example request:

```json
{
  "benchmark_id": "DEP-INF-DEMO-001",
  "configuration": {
    "number_of_studies": 12,
    "replications": 1000,
    "effects_per_study": 3,
    "cluster_size_design": "unbalanced",
    "true_mean": 0.0,
    "true_tau_squared": 0.25,
    "true_within_cluster_correlation": 0.60,
    "working_within_cluster_correlation": 0.10,
    "working_tau_squared": 0.25,
    "study_effect_distribution": "normal",
    "sampling_distribution": "student_t",
    "sampling_t_df": 5,
    "within_study_se_design": "heterogeneous",
    "min_within_study_se": 0.20,
    "max_within_study_se": 0.90,
    "seed": 20261107
  }
}
```

## Validation approach

- A fixed four-cluster fixture has an analytic CR2 variance and Satterthwaite df (`sample variance / G` and `G-1` when there is one equally weighted observation per cluster).
- CR0 is cross-checked against `statsmodels.WLS` plus `cov_cluster(use_correction=False)` when Statsmodels is installed.
- An additional unequal-weight, multi-record fixture is supplied for independent CR2 comparison using R `clubSandwich`; the release environment did not contain `Rscript`, so that external CR2 comparison is not reported as passed.
- Full SQLite migration, digest, authorization, API and append-only tests are part of release validation.

## Methodological references

- Hedges, L. V., Tipton, E., & Johnson, M. C. (2010). Robust variance estimation in meta-regression with dependent effect size estimates. *Research Synthesis Methods*, 1(1), 39–65. DOI: [10.1002/jrsm.5](https://doi.org/10.1002/jrsm.5).
- Tipton, E. (2015). Small sample adjustments for robust variance estimation with meta-regression. *Psychological Methods*, 20(3), 375–393. DOI: [10.1037/met0000011](https://doi.org/10.1037/met0000011).
- Pustejovsky, J. E., & Tipton, E. (2018). Small-sample methods for cluster-robust variance estimation and hypothesis testing in fixed effects models. *Journal of Business & Economic Statistics*. DOI: [10.1080/07350015.2016.1247004](https://doi.org/10.1080/07350015.2016.1247004).
- CRAN `clubSandwich` 0.7.0 documentation, published 2026-05-04: [package page](https://cran.r-project.org/web/packages/clubSandwich/index.html).
- `metafor::robust()` documentation: [cluster-robust tests and confidence intervals](https://rdrr.io/cran/metafor/man/robust.html).
