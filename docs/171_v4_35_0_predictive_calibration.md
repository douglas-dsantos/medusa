# MEDUSA V4.35.0 — Predictive Calibration, Proper Scoring & Heavy-Tail Robustness

## 1. Objective

V4.35.0 extends the V4.34 predictive-method comparison with a proper score for the entire predictive distribution, heavy-tailed and contaminated random-effects data-generating processes, paired method comparisons and checkpoint flushing after each scenario chunk.

The release is an isolated synthetic research laboratory. It does not change production evidence pooling or the dependent-effect/compound-symmetry model.

## 2. Methods compared

The campaign compares five predictive methods:

- Nagashima–Noma–Furukawa confidence-distribution parametric prediction interval;
- Edgington PCD-full;
- Edgington PCD-fixed;
- Higgins–Thompson–Spiegelhalter with DerSimonian–Laird and t(K-2);
- Partlett–Riley with REML, Hartung–Knapp variance and t(K-2).

Forecast samples are generated from each fitted predictive distribution for scoring. The public/default predictive-method responses do not expose samples unless explicitly requested by the research validation routine.

## 3. Proper predictive score

The campaign adds empirical-distribution continuous ranked probability score (CRPS):

`CRPS(F_hat, y) = mean_i |x_i - y| - (1 / (2 M^2)) sum_i sum_j |x_i - x_j|`.

The empirical distribution is formed by the method's predictive Monte Carlo draws. The expected score conditional on each generated meta-analysis is approximated using `score_target_draws` independent future-effect draws from the known synthetic data-generating process. The default is 256; allowed range is 64–5,000.

The implementation evaluates the pairwise term using sorted forecast draws and prefix sums, and computes the observation term through binary search/prefix sums rather than materializing a large target-by-forecast matrix.

Lower CRPS is better. CRPS is reported with:

- mean across meta-analysis replications;
- outer Monte Carlo standard error;
- distribution quantiles;
- mean within-dataset target-draw Monte Carlo standard error;
- paired CRPS differences against PCD-full with normal-approximation 95% intervals.

Paired intervals are descriptive, unadjusted for multiple comparisons, and do not establish superiority. Random forecast-draw Monte Carlo error is also present.

## 4. New data-generating processes

Random effects are standardized to mean zero and variance one, then multiplied by `sqrt(true_tau_squared)`:

- Student-t with 3 degrees of freedom;
- Student-t with 5 degrees of freedom;
- contaminated normal: 95% N(0,1) and 5% N(0,25), standardized by `sqrt(2.2)`.

Existing normal, skew-normal, uniform and bimodal DGPs remain supported. Within-study sampling errors are still independent normal with fixed known standard errors. The analysis methods continue to use a normal random-effects working model. Thus, all non-normal DGPs are deliberate model-misspecification stress tests, not evidence that the fitting procedures are valid under those alternatives.

The campaign also computes the theoretical central interval width of the true future-effect distribution and reports mean observed prediction-interval width relative to that oracle width. The ratio is undefined when true tau-squared is zero because the future-effect distribution is degenerate.

## 5. Conditional coverage interpretation

For each generated meta-analysis, coverage is computed from the exact known CDF of the synthetic future-effect DGP. For tau-squared equal to zero, future effect equals the true mean exactly and conditional coverage is an indicator (zero or one). For nonzero heterogeneity, coverage is an analytic DGP probability for each interval. The distribution across datasets is preserved; average coverage alone is not used as the sole calibration diagnostic.

## 6. Resumable execution

`run_predictive_validation_campaign` and `scripts/run_predictive_campaign_v435.py` provide:

- deterministic seed from base seed + scenario + outer replication index;
- JSON checkpoint with a digest of the normalized configuration;
- atomic write to a temporary file, flush/fsync, and `os.replace`;
- checkpoint flush after every scenario batch, so a later interrupted scenario does not discard earlier scenario chunks;
- incompatible config/schema rejection;
- bounded batches and predictive draw budgets.

A single runner must own a given checkpoint path. Concurrent writers to the same checkpoint are not supported. A crash during an active scenario batch can lose at most that scenario batch's uncommitted work. Checkpoint JSON grows with the number of replications because raw conditional coverage and interval-width values are retained.

Example 1, small pilot:

```bash
PYTHONPATH=src python scripts/run_predictive_campaign_v435.py \
  --config examples/v435_predictive_calibration_focused.json \
  --checkpoint results/my_v435_campaign.json --max-batches 5
```

Example 2, high-replication template (1,000 outer replications per scenario):

```bash
PYTHONPATH=src python scripts/run_predictive_campaign_v435.py \
  --config examples/v435_predictive_calibration_1000rep.json \
  --checkpoint results/my_v435_1000rep_campaign.json --max-batches 1
```

Repeat the second command using the same config and checkpoint to resume. The 1,000-replication template is supplied but was not completed during this release.

## 7. Scope limits

- One independent effect per study only.
- Known/fixed within-study variances and independent normal sampling errors.
- No dependent-effect, multivariate, shared-control or compound-symmetric prediction model.
- The caller-declared synthetic provenance is not forensic verification.
- No clinical use, patient data, diagnosis, prognosis, treatment or production pooling.
- CRPS and coverage pilots are simulation diagnostics, not biological validation.
- R package-level comparisons remain separate from deterministic Python tests and must be executed before claiming independent replication.

## 8. Methodological sources

- *Assessing the properties of the prediction interval in random-effects meta-analysis*. Research Synthesis Methods. 2026;17(3):517–537. DOI: `10.1017/rsm.2025.10055`. This study examines mean/median coverage, the distribution of coverage probabilities, interval length and robustness to non-normal random effects; it also reports CRPS comparisons.
- Kronthaler D, Held L. *Prediction intervals for random-effects meta-analysis based on confidence distributions and Edgington's method*. Biometrics. Published 2026-10-07. DOI: `10.1093/biomtc/ujag167`.
- Nagashima K, Noma H, Furukawa TA. *Prediction intervals for random-effects meta-analysis: a confidence distribution approach*. Research Synthesis Methods. 2019;28(6):1689–1702. DOI: `10.1177/0962280218773520`.
