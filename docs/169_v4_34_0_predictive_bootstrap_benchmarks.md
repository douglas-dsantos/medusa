# MEDUSA V4.34.0 — Independent Predictive Benchmarks & Resumable Validation

## 1. Scope

V4.34 introduces a separate prediction-interval laboratory for conventional random-effects meta-analysis with one effect estimate per independent study. It does not replace the MEDUSA dependent/multilevel evidence-synthesis model. All new campaigns require synthetic provenance and are exploratory.

## 2. Nagashima–Noma–Furukawa procedure

The implementation follows the confidence-distribution construction described by Nagashima, Noma and Furukawa (2019; DOI: 10.1177/0962280218773520):

1. Form the observed fixed-weight Cochran statistic `Q` using `v_i = 1 / s_i^2`.
2. For a candidate `tau_squared`, construct the generalized quadratic-form matrix `Sigma^(1/2) A Sigma^(1/2)`, where `Sigma = diag(s_i^2 + tau_squared)` and `A = diag(v) - v v' / sum(v)`.
3. Evaluate the distribution of the positive weighted sum of independent `chi-square(1)` variables using its eigenvalues. The rank-two case uses a Bessel-I0 density integral; higher rank uses Imhof characteristic-function inversion.
4. Construct `H(tau_squared) = 1 - F_Q(Q_observed; tau_squared)`, draw uniforms from this confidence distribution and truncate draws at the zero boundary when required.
5. For each draw, compute the inverse-variance weighted mean and Hartung variance; combine `mu_tilde + Z * sqrt(tau_squared) - T_(K-1) * SE_H` for the predictive distribution.
6. Report equi-tailed intervals, numerical integration error, zero-boundary mass, adaptive grid size and inversion diagnostics.

The generalized-Q distribution is evaluated numerically, not symbolically. The confidence-distribution inverse uses a finite adaptive geometric grid and monotone PCHIP interpolation; output records this approximation. The routine accepts only 3–50 studies, 1,000–200,000 predictive draws, and an explicit independent normal-normal design declaration plus synthetic caller attestation.

## 3. Comparators

The campaign evaluates five methods:

- Nagashima confidence-distribution parametric-bootstrap prediction interval (`pimeta::pima(method="boot")` reference).
- PCD-full and PCD-fixed based on Edgington confidence distributions (`edgemeta::PredDist(method="PCD-full")` reference for PCD-full).
- Higgins–Thompson–Spiegelhalter (HTS): DerSimonian–Laird heterogeneity estimate, conventional variance of the pooled mean and `t_(K-2)` reference.
- Partlett–Riley/Hartung–Knapp: REML heterogeneity, Hartung–Knapp variance of the pooled mean and `t_(K-2)` reference.

The official `pimeta` documentation distinguishes HTS (DL, `K-2` df) from HK/Partlett–Riley (REML + Hartung–Knapp, `K-2` df). V4.34 corrects an earlier provisional label that had conflated a `K-1` comparator with HTS.

## 4. Distributional stress tests

True random effects may be drawn from:

- Standard normal.
- Standardized skew-normal (shape 6).
- Uniform on `[-sqrt(3), sqrt(3)]`.
- Symmetric bimodal mixture `0.5*N(-0.8, 0.6^2) + 0.5*N(0.8, 0.6^2)`.

Each has population mean zero and variance one. Within-study sampling errors remain independent normal with fixed standard errors linearly spaced from 0.22 to 0.72. The prediction procedures are still fitted under normal random-effects working assumptions. Thus non-normal scenarios are misspecification stress tests, not model validation or an assertion that the normal assumptions hold.

Conditional coverage is evaluated under the known true DGP CDF (not automatically under a normal approximation). For zero heterogeneity, the predictive target is degenerate at `true_mu`, and conditional coverage is the indicator that `true_mu` lies inside the interval.

## 5. Resumable Monte Carlo engine

`run_predictive_validation_campaign` and `scripts/run_predictive_campaign_v434.py` provide:

- Independent deterministic seeds derived from the master seed, scenario ID and replication index.
- Atomic JSON checkpoint writes after each completed batch.
- Resume only when the SHA-256 digest of the normalized configuration matches.
- Explicit scenario status, completed/valid counts, failure counts and failure-type totals.
- Estimated predictive draw-unit budget per batch; batches above five million work units and CLI invocations above ten million work units are rejected before execution.
- Distribution of conditional coverage across outer datasets: mean, median, MCSE of the mean, standard deviation, skewness, 5th/25th/50th/75th/95th percentiles, and fractions below/near/above the nominal target.
- Mean interval width by method and nominal level.

The example config requests 1,000 outer data sets for each of 36 scenarios (3 study counts x 3 heterogeneity values x 4 random-effects distributions). It uses one replication per scenario per batch. The campaign has not been run to completion in this release. Checkpoint JSON preserves raw coverage/width values to support exact summary reconstruction, so storage grows with campaign size; users should begin with a subset of scenarios and inspect disk capacity.

## 6. External validation

`scripts/run_r_reference_crosscheck_v434.R` runs:

- `pimeta::pima(method="boot")` for Nagashima;
- `pimeta::pima(method="HTS")` for HTS;
- `pimeta::pima(method="HK")` for Partlett–Riley/HK;
- `edgemeta::PredDist(method="PCD-full")` for the Edgington comparator.

Fixture: `examples/v434_reference_fixture.json`, generated from a seeded normal-normal synthetic DGP. `scripts/run_python_reference_fixture_v434.py` writes the Python endpoints; `scripts/run_r_reference_crosscheck_v434.R` writes R package endpoints; `scripts/compare_reference_outputs_v434.py` checks the four corresponding interval pairs under user-predeclared absolute/relative tolerances. The comparator verifies that both outputs refer to the same synthetic effects, standard errors, seed and confidence level, and that the R run attests to external execution. Monte Carlo implementations may differ due to RNG streams and numerical integration; tolerances must be predeclared before comparison. R/Rscript and package-level checks were unavailable in this release environment, so independent agreement is not claimed.

## 7. Boundaries

- One independent effect per study only; no multiple correlated effects, shared controls, network meta-analysis, moderators or compound-symmetric covariance.
- Variances/SEs are treated as known/fixed, a substantive assumption; use of estimated SEs makes exact generalized-Q results approximate.
- Normal random-effects working model is required for Nagashima/PCD; non-normal scenarios are intentionally misspecified stress conditions.
- Simulation success is not biological or clinical validation.
- No patient data, clinical inference, diagnosis/treatment support, medical-device function or production evidence pooling is enabled.
- No DB schema changes and no public API endpoint were added.

## References

- Nagashima K, Noma H, Furukawa TA. Prediction intervals for random-effects meta-analysis: a confidence distribution approach. *Stat Methods Med Res.* 2019;28(6):1689–1702. DOI: 10.1177/0962280218773520.
- Kronthaler D, Held L. Prediction intervals for random-effects meta-analysis based on confidence distributions and Edgington's method. *Biometrics.* 2026. DOI: 10.1093/biomtc/ujag167.
- `pimeta` function documentation: `pima`; `edgemeta` reference implementation and package documentation.
