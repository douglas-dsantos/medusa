# MEDUSA V4.27.0 — Variance Component Estimation & Covariance Structure Identification

## Objective

V4.27.0 adds a synthetic-only profile-REML laboratory for estimating a study-level random-intercept variance (`tau_squared`) and a compound-symmetric within-study sampling-error correlation (`rho`). It compares two candidate sampling-error structures under the same fixed-effect design: independence (`rho = 0`) and compound symmetry (estimated `rho`). A third oracle comparator fixes `rho` at its known data-generating value; it is strictly a simulation reference.

## Statistical model

For study `g` and effect `j`:

`y_gj = beta_0 + beta_1 * x_g + u_g + epsilon_gj`

- `u_g` is an independent study random intercept with variance `tau_squared`.
- `epsilon_g` has known marginal standard errors and an exchangeable sampling-error correlation `rho` within study.
- Study clusters are independent.
- `x_g` is one standardized study-level moderator.

The marginal block covariance is:

`V_g = tau_squared * J_g + D_g * R_g(rho) * D_g`

where `D_g = diag(se_gj)` and `R_g(rho)` is compound-symmetric with unit diagonal and off-diagonal correlation `rho`.

The restricted log-likelihood profiles over `tau_squared >= 0`; for the compound-symmetry candidate it jointly optimizes `rho` inside the positive-definite admissible region. The independent candidate fixes `rho = 0`. Fixed effects are estimated by GLS at each covariance parameter value.

## Candidate structures and comparison

1. `independence_sampling_errors`: `R_g = I` and `rho = 0`.
2. `compound_symmetry_estimated`: one common within-study sampling-error correlation estimated from the synthetic observations.
3. `oracle_true_rho`: compound symmetry with `rho` fixed to the known simulation value; this is not an analysis option for observed evidence.

AIC, AICc and BIC are reported for the first two candidates. The fixed-effect design is identical, making the REML-based covariance-structure comparison meaningful as an exploratory comparison. AICc selection is not treated as proof of the true structure, and no likelihood-ratio p-value is reported for variance components on a boundary.

## Identifiability and diagnostics

The benchmark reports convergence failures, estimates at the lower/upper parameter boundaries, eigenvalue/condition-number diagnostics, and the frequency with which AICc prefers compound symmetry. Flat profile likelihoods, boundary estimates and unstable `rho` estimates indicate weak identification. This release does not compute profile-likelihood confidence intervals for `tau_squared` or `rho`.

`rho` here describes within-study sampling-error correlation under the assumed exchangeable design. It is not the correlation of random effects. In real meta-analysis, sampling-error covariance should ordinarily be derived from study design, arm overlap and effect-size formulae where possible; freely estimating it from a small set of observed effects can be weakly identified and confounded with heterogeneity.

## Reproducibility and external reference

- Fixed deterministic fixture: `MEDUSA-REML-CS-20261107-01` (72 synthetic observations).
- Generator: NumPy `default_rng` / PCG64 with seed `20261107`.
- Dense matrix identity check: block REML log-likelihood and GLS coefficients agree with an independently constructed full block-diagonal covariance calculation within `1e-10`.
- External comparison target: `metafor 5.2-1`, using `rma.mv(yi, V, mods = ~ moderator, random = ~ 1 | study_id, method = "REML")` and an outer profile over `rho`.
- Fixture CSV: `results/reml_metafor_fixture_v427.csv`.
- Python expected values: `results/reml_metafor_fixture_expected_v427.json`.
- External script: `scripts/validate_reml_metafor_v427.R`.
- Rebuild fixture: `PYTHONPATH=src python scripts/export_reml_fixture_v427.py`.
- Run external check where R is available: `Rscript scripts/validate_reml_metafor_v427.R results/reml_metafor_fixture_v427.csv`.

`metafor` documentation describes `rma.mv` support for full sampling variance-covariance matrices, random effects nested by study and REML estimation. The documentation also recommends examining profile likelihoods for parameter identifiability. See <https://wviechtb.github.io/metafor/reference/rma.mv.html> and <https://metafor-project.org/doku.php/updates>.

The external R/`metafor` script was not executed in the release environment because R/Rscript is unavailable. The dense-matrix formula cross-check is an independent mathematical implementation check, not external package equivalence.

## API and persistence

- `POST /biological-network/evidence-synthesis/variance-component-benchmarks`
- `GET /biological-network/evidence-synthesis/variance-component-benchmarks/{benchmark_id}`
- Immutable table: `biological_evidence_synthesis_variance_component_benchmarks`
- Alembic migration: `0038_variance_component_estimation`

Only `curator` and `admin` can create a benchmark. `viewer`, `researcher`, `curator` and `admin` can retrieve one. A SHA-256 digest binds the benchmark ID, method version, normalized parameters, software versions and result. SQLite/PostgreSQL append-only triggers follow the established project pattern.

## Scope exclusions

- No patient, clinical or human-subject data.
- No observed evidence package can be submitted to this synthetic benchmark endpoint.
- No production dependent-effect pooling is enabled.
- No variance-component confidence intervals or tests are implemented.
- No AR(1), unstructured, heterogeneous compound-symmetry, nested random-slope or cross-classified structures are implemented.
- No automatic selection of covariance structure is used for production analyses.
- Mathematical simulation does not establish biological validity or causal interpretation.
