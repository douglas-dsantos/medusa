# Next milestone — MEDUSA V4.34.0

## Independent predictive-interval benchmarks and resumable high-replication validation

1. Add a Nagashima-style parametric-bootstrap prediction interval using a carefully reproduced algorithm and compare it against PCD-full, PCD-fixed and HTS-REML/HKSJ variants.
2. Validate formulas and edge cases against the authors' `edgemeta` R package and an independent implementation; record package versions, tolerances and reproducible seeds.
3. Add non-normal random-effects stress conditions: skew-normal, uniform and bimodal mixtures. Keep normal-model PCD eligibility flags explicit; do not silently present the normal PCD as validated under misspecification.
4. Build a resumable, batched Monte Carlo campaign runner with immutable chunk results, deterministic independent seed streams, checkpoint integrity and explicit partial-completion state.
5. Increase outer simulation counts to 1,000 or more per scenario and predictive draws toward the paper's 100,000 recommendation, with target Monte Carlo precision and compute-budget estimates.
6. Track mean and median conditional coverage, coverage quantiles, skewness, lower-tail failure rates, interval length/sharpness, computation time and nonconvergence.
7. Extend scenarios to study counts 3, 4, 5, 7, 10, 15, 20, 30 and 50, boundary/positive heterogeneity, varied standard-error structures and heterogeneity-to-within-study variance ratios.
8. Consider highest-confidence-density prediction intervals and confidence probabilities for prespecified thresholds only after independent implementation checks.

No clinical use or production pooling is enabled by simulation success. The independent one-effect-per-study prediction module remains separate from the dependent/multilevel synthesis engine.
