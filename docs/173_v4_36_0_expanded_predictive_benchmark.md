# MEDUSA V4.36.0 — Expanded Prediction-Interval Benchmark & Distributional Calibration

## Purpose

V4.36 expands the separate synthetic prediction-interval laboratory to reproduce the *method roster* of Mátrai et al. (2026), add the Wang–Lee ensemble comparator, and add a randomized ensemble-rank PIT diagnostic. It does not claim an exact replication of the article's entire simulation design.

The motivating result is that the mean expected coverage of a prediction interval can conceal a strongly asymmetric distribution of dataset-specific conditional coverage when the number of studies is small. Mean coverage, median coverage, lower-tail quantiles and the full distribution therefore remain separate outputs.

## Method roster

The benchmark has ten methods:

1. Nagashima–Noma–Furukawa parametric bootstrap.
2. PCD-full (Edgington confidence-distribution method).
3. PCD-fixed (Edgington fixed-heterogeneity comparator).
4. HTS-DL t(K−2).
5. HTS-REML t(K−2).
6. HTS-HKSJ t(K−2), using REML heterogeneity and the Hartung–Knapp–Sidik–Jonkman variance estimate.
7. HTS-DL t(K−1).
8. HTS-HKSJ t(K−1), using REML heterogeneity and the HKSJ variance estimate.
9. HTS-DL normal (z).
10. Wang–Lee empirical ensemble.

The six HTS variants correspond to Table 2 of Mátrai et al. (2026). The paper studies the first, fourth, fifth, sixth, seventh, eighth and ninth variants in the roster as well as Nagashima and Wang–Lee; PCD-full and PCD-fixed are additional MEDUSA comparators based on the separate confidence-distribution work.

For Wang–Lee, the transformed observed effects are calculated as

`theta_star_k = mu_REML + sqrt(tau2_REML / (tau2_REML + v_k)) * (y_k - mu_REML)`.

This release explicitly selects the REML plug-in estimate for `tau_squared` and `mu`, and uses linear empirical quantiles from the K transformed effects. The estimator choice and finite-K ensemble are recorded in the output; they should not be silently treated as an interchangeable implementation choice.

## Randomized ensemble-rank PIT

For each future target effect, the engine independently resamples a finite ensemble from that method's predictive Monte Carlo sample. The observed synthetic future effect is ranked relative to its own ensemble. Ties receive a randomized admissible rank and independent uniform jitter spreads the rank within its rank bin.

A calibrated ensemble and its verifying target should be exchangeable, yielding equally likely ranks over repeated independent forecast–target cases. The report includes ten-bin histograms, pooled PIT moments, tail rates and the distribution of per-dataset bin discrepancies.

The diagnostic is descriptive. A nearly flat pooled rank histogram does not prove calibration, conditional reliability, correct dependence structure or model validity. The dependence among multiple targets associated with the same simulated meta-analysis also means that the histogram must not be interpreted as an independent-sample hypothesis test. No PIT p-value is generated.

## Simulation design and assumptions

- One independent effect per study.
- Independent normal within-study sampling errors.
- Within-study variances are treated as known.
- Standard errors follow the fixed deterministic design linearly spaced from 0.22 to 0.72.
- Analysis methods use a normal random-effects working model.
- DGP distributions include normal, skew-normal (one fixed skewness setting), uniform, bimodal, Student-t(3), Student-t(5) and contaminated normal.
- Conditional coverage uses the declared true DGP; CRPS and rank-PIT use independently generated future true effects.
- Each target receives a fresh independently resampled ensemble for the rank diagnostic, avoiding reuse of one fixed finite ensemble across multiple targets.

The 1,000-replication example covers K = 3, 4, 5, 7, 10, 15, 20, 30, 100, two heterogeneity values and four selected random-effects distributions (72 scenarios). It is a practical subset inspired by the published design, not an exact replication. In particular, it does not simulate two-arm sample-size-dependent mean-difference standard errors or random within-study variance estimates, uses one skew-normal setting, and uses 1,000 internal bootstrap draws in the template rather than the paper's 5,000. The full paper evaluated conventional HTS/ensemble methods over 5,000 outer datasets per scenario and the parametric bootstrap over 1,000 outer datasets because it is computationally intensive.

## Output interpretation

Each scenario reports:

- conditional coverage mean, median, quantiles, skewness, Monte Carlo uncertainty and fractions around/below/above nominal;
- interval width and width relative to the true-DGP oracle width (undefined when true heterogeneity is zero);
- empirical-distribution CRPS, within-dataset target Monte Carlo uncertainty and outer Monte Carlo uncertainty;
- paired CRPS differences versus PCD-full, descriptive and unadjusted;
- randomized ensemble-rank PIT histograms and per-dataset discrepancy summaries.

A lower CRPS is better for the empirical predictive distribution in the scenario studied, but it does not by itself establish correct nominal coverage. Coverage, width, CRPS and rank-PIT measure different properties; none should be used alone to rank or promote a method.

## Reproducibility and limits

Campaign seeds are derived from the base seed, scenario identifier and replication index. Each target-specific rank ensemble is independently seeded by method and replication. Checkpoints are atomically written after each scenario batch. A single process must own a checkpoint at a time.

This remains a synthetic research benchmark. It does not enable clinical prediction, diagnosis, treatment, patient-data processing or production synthesis. It does not validate methods for correlated effects, multiple outcomes per study, unknown within-study variances, meta-regression or non-normal sampling errors.

## References

- Mátrai P, Kói T, Sipos Z, Farkas N. (2026). Assessing the properties of the prediction interval in random-effects meta-analysis. *Research Synthesis Methods*, 17(3), 517–537. DOI: 10.1017/rsm.2025.10055.
- Wang W, Lee C. (2019). A simple method to estimate prediction intervals and predictive distributions. *Research Synthesis Methods*. DOI: 10.1002/jrsm.1345.
- Kronthaler D, Held L. (2026). Prediction intervals for random-effects meta-analysis based on confidence distributions and Edgington's method. *Biometrics*. DOI: 10.1093/biomtc/ujag167.
- Hamill TM. (2001). Interpretation of rank histograms for verifying ensemble forecasts. *Monthly Weather Review*, 129(3), 550–560. DOI: 10.1175/1520-0493(2001)129<0550:IORHFV>2.0.CO;2.
