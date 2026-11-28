# MEDUSA V4.23.0 — Simulation-Based Statistical Verification

## Purpose

V4.23.0 adds an isolated, reproducible Monte Carlo benchmark for the meta-analysis estimators already present in V4.22.0. The benchmark is a software/method-validation tool. It does not ingest evidence records and does not make clinical or biological claims.

## Declared data-generating process

For each replication, with `k` studies:

\[
\theta_i \sim N(\mu,\tau^2), \qquad y_i\mid\theta_i \sim N(\theta_i,v_i)
\]

The true mean `mu`, true between-study variance `tau²`, and within-study variances `v_i` are known by construction. Within-study standard errors are either balanced (one fixed SE for every study) or heterogeneous (independent uniform draws between the configured minimum and maximum). The implementation uses NumPy `default_rng` with the PCG64 generator and records the seed.

The same generated studies are evaluated under:

- DerSimonian-Laird moments;
- restricted maximum likelihood (REML);
- Paule-Mandel empirical quadratic estimation.

For each estimated `tau²`, the benchmark calculates a random-effects weighted mean and 95% Student-t intervals with `k - 1` degrees of freedom using:

- standard Hartung-Knapp scale `q_HK = Q(tau²)/(k-1)`;
- modified Hartung-Knapp scale `max(1, q_HK)`.

Metrics include tau-squared mean/median, bias, Monte Carlo SE of bias, RMSE and zero-boundary rate; pooled-mean bias and RMSE; interval coverage probability, coverage Monte Carlo SE and mean interval width. Convergence failures and valid-replication rate are explicitly counted.

## Independent reference fixture

The fixed fixture `medusa-crosscheck-normal-normal-001` contains four synthetic effects and known sampling variances. It compares:

- DL and Paule-Mandel with `statsmodels.stats.meta_analysis.combine_effects` (`chi2` and `iterated` methods);
- REML with a separate bounded scalar minimization of the restricted log-likelihood, rather than MEDUSA's score-root solver.

The cross-check uses a tau-squared tolerance of `1e-7` for DL/PM and `1e-6` for REML, with matching pooled means. `statsmodels` is optional and installed with `pip install -e ".[stats]"`; if absent, its two checks are reported as unavailable and the overall status is `partial`, not passed.

## API and persistence

- `POST /biological-network/evidence-synthesis/simulation-benchmarks`
- `GET /biological-network/evidence-synthesis/simulation-benchmarks/{benchmark_id}`

A curator or admin can create a benchmark; viewer, researcher, curator or admin can retrieve it. The immutable record preserves the data-generating process, seed, replication count, software versions, Monte Carlo results, independent reference results and SHA-256 digest. Migration `0034_statistical_simulation_benchmarks` adds SQLite and PostgreSQL append-only triggers.

## Bounds and interpretation

- `3 <= k <= 30`;
- `100 <= replications <= 5000`;
- `k * replications <= 100000`;
- balanced SE must be positive; heterogeneous SE bounds must be positive and ordered;
- only the univariate normal-normal random-effects DGP is implemented.

Coverage is conditional on this DGP. The simulation does not represent dependence, shared controls, multi-arm trials, repeated effects, missingness, selective reporting, outliers, skewed sampling distributions, non-normal true effects, estimated within-study variances, unit harmonization or biological mechanisms. A single cross-implementation fixture is not an equivalence certificate. Monte Carlo standard errors represent simulation noise, not uncertainty in real biological estimates. Synthetic-only; not for diagnosis, prognosis, treatment or clinical decisions.
