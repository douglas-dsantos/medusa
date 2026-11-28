# MEDUSA V4.26.0 — Multilevel Dependence Models & External CR2 Validation Foundation

## Purpose and scope

V4.26.0 adds a synthetic, bounded one-moderator GLS meta-regression benchmark. Independent study clusters contain multiple effect records. The data-generating process contains a study random intercept plus correlated within-study sampling errors. The fixed moderator is measured at study level and repeated for effect records in that study.

This release is an experimental inference laboratory, not a production meta-analysis engine. It does not estimate variance components from real evidence, infer an unknown within-study covariance matrix, support within-study moderators, conduct multi-parameter Wald/F tests, or enable dependent-effect pooling in the production synthesis pathway.

## Data-generating process

For study `g` and effect record `j`:

\[
y_{gj}=\beta_0+\beta_1 x_g+u_g+\epsilon_{gj}.
\]

The independent unit is the study cluster. `u_g` is a study-level random intercept with declared variance `tau_squared_true`. Sampling errors have known standard errors and an exchangeable within-study correlation `rho_true` in the synthetic data-generating process.

The true covariance block is:

\[
V_g^{true}=\tau^2_{true}\mathbf 1\mathbf 1^T+D_gR(\rho_{true})D_g.
\]

The analyst separately supplies a working covariance:

\[
V_g^{work}=\tau^2_{work}\mathbf 1\mathbf 1^T+D_gR(\rho_{work})D_g.
\]

The working covariance is an input, not an estimate. The benchmark records whether its parameters match the DGP. Normal and variance-standardized Student-t random-intercept and sampling-error distributions are available. Cluster sizes may be balanced or unbalanced.

## Estimation

Each block is whitened using a Cholesky factor of the declared working covariance. The stacked whitened design has two columns: an intercept and one study-level moderator. The fixed-effect estimator is GLS:

\[
\hat\beta=(\tilde X^T\tilde X)^{-1}\tilde X^T\tilde y.
\]

The data-generating process contains a random intercept, but the benchmark does not estimate its variance. Instead, it evaluates the consequences of a declared working covariance and uses study-cluster sandwich estimators for uncertainty.

## Variance estimators

- **Working model:** inverse GLS information; a model-based comparator.
- **CR0:** uncorrected cluster sandwich with a t reference using `G-p` degrees of freedom.
- **CR1-G:** CR0 multiplied by `G/(G-1)`, also using a t reference with `G-p` degrees of freedom. This is an explicitly named MEDUSA comparator and is not asserted to match every software convention for CR1.
- **CR2:** bias-reduced linearization adjustment under the whitened identity target, with `A_g=(I-H_gg)^(-1/2)`. Coefficient-specific scalar Satterthwaite degrees of freedom are obtained from the quadratic-form approximation.
- **CR3:** leverage adjustment `A_g=(I-H_gg)^(-1)` as a jackknife-style comparator. This release uses `G-p` reference degrees of freedom and does not claim package-wide equivalence with CR3 implementations.

Only single coefficient intervals are produced. No multi-parameter contrast or moderator-selection procedure is included.

## Numerical reference fixture

`scripts/validate_cr2_clubsandwich_v426.R` recreates a fixed whitened-GLS fixture using base R `lm()` and `clubSandwich::vcovCR(type="CR2", target=I)`, followed by `clubSandwich::coef_test(test="Satterthwaite")`.

The expected coefficient vector is:

- intercept: `0.9908816896228978`
- moderator: `0.24506389659116024`

The expected CR2 covariance matrix is:

\[
\begin{bmatrix}
0.017257062267609286 & 0.01176387543268758\\
0.01176387543268758 & 0.027237161001162122
\end{bmatrix}
\]

The expected scalar Satterthwaite degrees of freedom are `3.592016288530506` (intercept) and `2.217842797749706` (moderator).

The script pins `clubSandwich` 0.7.0. The package supports CR2 and Satterthwaite coefficient tests across several model classes, including `lm`, `gls`, and `rma.mv`; its current reference manual also documents CR3 and other cluster adjustments. Package-level CR2 execution was not available in this release environment because R/Rscript was not installed. Therefore, package equivalence remains unverified. A separate dense-matrix algebraic identity fixture passed but is not a substitute for external software validation.

## Operating characteristics

The Monte Carlo runner reports, for intercept and moderator separately:

- bias and Monte Carlo SE of bias;
- RMSE;
- empirical 95% interval coverage and Monte Carlo SE of coverage;
- average interval width and average standard error;
- coefficient-specific CR2 Satterthwaite degrees of freedom;
- null rejection rate when the true coefficient is zero, or rejection rate under the declared alternative;
- valid replication rate and numerical convergence failures.

These metrics are conditional on each explicitly declared simulation scenario. A method is not selected because it yields narrower intervals or greater rejection rates.

## API and persistence

- `POST /biological-network/evidence-synthesis/multilevel-inference-benchmarks` — curator/admin.
- `GET /biological-network/evidence-synthesis/multilevel-inference-benchmarks/{benchmark_id}` — viewer/researcher/curator/admin.

Records are stored in the append-only table `biological_evidence_synthesis_multilevel_inference_benchmarks`, created by migration `0037_multilevel_dependence_inference`. Parameters, software versions, result JSON and SHA-256 digest are stored. The API reports `synthetic_only=true`, `clinical_use_authorized=false`, and `production_pooling_authorized=false`.

## Scientific boundaries

1. The moderator is study-level and is repeated across effects within a study; there is no within-study moderator or moderator-by-arm interaction.
2. The DGP contains a study random intercept, but no variance component is estimated by the fitted procedure.
3. The sampling-error covariance and random-intercept variance used for GLS are supplied by the analyst; unknown covariance estimation is not implemented.
4. CR2 is restricted to a whitened identity target and coefficient-specific scalar Satterthwaite degrees of freedom. Independent execution against `clubSandwich` is still required.
5. CR3 is a comparator using `G-p` reference degrees of freedom; it is not a universally certified inferential procedure.
6. No multi-parameter Wald/F tests, wild-cluster bootstrap, network meta-analysis or production dependent-effect pooling is enabled.
7. Synthetic operating characteristics do not establish biological validity, causality, rejuvenation, clinical validity or therapeutic effectiveness.
8. Clinical or patient data must not be entered. Real clinical data require governance, legal basis, ethics and regulatory authorization.

## Methodological references

- Hedges, L. V., Tipton, E., & Johnson, M. C. (2010). Robust variance estimation in meta-regression with dependent effect size estimates. *Research Synthesis Methods*, 1(1), 39–65. [https://doi.org/10.1002/jrsm.5](https://doi.org/10.1002/jrsm.5)
- Tipton, E. (2015). Small sample adjustments for robust variance estimation with meta-regression. *Psychological Methods*, 20(3), 375–393. [https://doi.org/10.1037/met0000011](https://doi.org/10.1037/met0000011)
- Pustejovsky, J. E., & Tipton, E. (2018). Small-sample methods for cluster-robust variance estimation and hypothesis testing in fixed effects models. *Journal of Business & Economic Statistics*. [https://doi.org/10.1080/07350015.2016.1247004](https://doi.org/10.1080/07350015.2016.1247004)
- `clubSandwich` 0.7.0, CRAN documentation, published 4 May 2026. [https://cran.r-project.org/web/packages/clubSandwich/index.html](https://cran.r-project.org/web/packages/clubSandwich/index.html)
- Pustejovsky, J. E. (2026). Meta-analysis with cluster-robust variance estimation, `clubSandwich` vignette. [https://cran.r-project.org/web/packages/clubSandwich/vignettes/meta-analysis-with-CRVE.html](https://cran.r-project.org/web/packages/clubSandwich/vignettes/meta-analysis-with-CRVE.html)
