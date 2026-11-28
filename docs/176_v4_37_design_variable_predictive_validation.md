# MEDUSA V4.37.0 — Design-variable predictive validation

## Scope

V4.37 extends the separate one-effect-per-independent-study prediction laboratory. It does not alter the pre-existing dependent-effect synthesis engine. All generated data are synthetic; this release does not authorize clinical use or production evidence pooling.

## Article-aligned two-arm data-generating process

For each study `k`, an integer total sample size `N_k` is split equally between experimental and control arms. Each arm has population variance `sigma^2 = 10` by default. Arm sample variances are generated independently as

`S^2_gk = sigma^2 * ChiSquare(n_gk - 1) / (n_gk - 1)`.

The observed within-study sampling variance is `Vhat_k = S^2_Ek/n_Ek + S^2_Ck/n_Ck` and the observed standard error is `sqrt(Vhat_k)`. The true sampling variance used to generate the study mean difference is `V_k = sigma^2/n_Ek + sigma^2/n_Ck`. The observed estimate is `y_k = theta_k + Normal(0, V_k)`, with `theta_k = mu + tau * Z_k` and `Z_k` drawn from the declared standardized random-effects distribution.

This distinction is deliberate: the meta-analysis methods condition on the realized estimated standard errors supplied to them. They do not receive the population sampling variances as known quantities. The generalized-Q confidence distribution is exact only under its fixed-known-variance normal model; here its use with estimated SEs is approximate, conditional on observed SEs.

## Scenario grid supported

- Independent study counts: `3, 4, 5, 7, 10, 15, 20, 30, 100`.
- Total sample-size designs: balanced totals `30, 50, 100, 200, 500, 1000, 2000`, plus repeating mixed totals `50, 100, 500`.
- True heterogeneity variance: `0.1, 0.2, 0.3, 0.5, 1, 2, 5`.
- Six random-effects DGP families used in the 2026 design: normal; skew-normal standardized to skewness `0.50`, `0.75`, or `0.99`; the authors' equal-weight EnvStats bimodal normal mixture; and uniform. The bimodal parameterization follows the public `Base_parameters.R` source: component means `mu ± 0.8*tau`, component variances `tau^2/5` and `0.52*tau^2`, each with probability `0.5`. The mixture has mean `mu` and variance `tau^2`. Additional stress DGPs `Student-t(3)`, `Student-t(5)` and contaminated normal are retained as MEDUSA extensions.

The complete published crossing is `9 x 8 x 7 x 6 = 3,024` scenarios. The included 72-scenario / 1,000-outer-replication JSON is a selected high-replication subset, not a full reproduction. The paper used method-specific replication counts; MEDUSA's common outer-replication setting is also not a reproduction of those method-specific counts. The source's mixed sample-size rule is the repeated deterministic sequence `50, 100, 500`, not a random draw. Full high-replication runs should be split into bounded scenario shards and resumed from separate checkpoint files.

## Prediction methods and diagnostics

The campaign reuses the V4.36 ten-method roster: Nagashima parametric bootstrap, PCD-full, PCD-fixed, six HTS/Partlett–Riley variants, and the Wang–Lee ensemble. It reports conditional coverage distributions, interval widths, CRPS and per-target randomized ensemble-rank PIT. These are distinct diagnostics; no single one establishes validity. The analysis working model remains normal-normal. Non-normal effect DGPs are misspecification stress tests, not a claim that the normal-based intervals are robust to arbitrary DGPs.

## External R references

`scripts/reference/run_v437_reference_replication.R` consumes `examples/v437_reference_fixture.csv` and invokes:

- `pimeta::pima(method="boot")` for Nagashima–Noma–Furukawa;
- `pimeta::pima(method="HTS")` and `pimeta::pima(method="HK")` for HTS and Partlett–Riley/HK;
- `cdmeta::cdmeta()` for confidence-distribution prediction;
- `metafor::rma.uni(method="REML", test="knha")` plus `predict(..., predtype="riley")`.

`cdmeta` documents that it obtains tau-squared bootstrap samples through `pimeta::pima()` when external tau-squared draws are not supplied. It also draws the conditional mean from a normal or t distribution, whereas MEDUSA PCD-full inverts an Edgington confidence distribution. Consequently, `cdmeta` is a related predictive benchmark, not an algorithmically identical PCD-full reference; no endpoint-equivalence tolerance is imposed. Its tau-squared component is not wholly independent of `pimeta`. A shared synthetic fixture is a software cross-check only; it does not prove general estimator equivalence or nominal coverage. R/Rscript was not available in the V4.37 build environment, so the reference runner was prepared but not executed.

## Reproducibility

The runner derives deterministic per-scenario and per-replication seeds, validates a configuration digest, writes checkpoints atomically, and supports resume only with the identical normalized configuration. A single process must own a checkpoint at a time. The included pilot has two scenarios, 10 outer replications each, 20 valid datasets and zero failures. This pilot is for functional verification only.

## References

- Mátrai P, Kói T, Sipos Z, Farkas N. Assessing the properties of the prediction interval in random-effects meta-analysis. *Research Synthesis Methods*. 2026;17(3):517–537. DOI: 10.1017/rsm.2025.10055.
- Nagashima K, Noma H, Furukawa TA. Prediction intervals for random-effects meta-analysis: a confidence distribution approach. *Stat Methods Med Res*. 2019. DOI: 10.1177/0962280218773520.
- Partlett C, Riley RD. Random effects meta-analysis: coverage performance of 95% confidence and prediction intervals following REML estimation. *Stat Med*. 2017;36(2):301–317. DOI: 10.1002/sim.7140.
- `pimeta` R package reference manual (CRAN; version recorded by the R runner).
- `cdmeta` R package reference manual (CRAN; version recorded by the R runner).
- `metafor` `predict.rma` reference manual (version recorded by the R runner).
- Authors' public simulation code: `https://github.com/peter-matrai/Sim_Matrai`, especially `Sim_Cont_Many.R` and `Base_parameters.R`.
