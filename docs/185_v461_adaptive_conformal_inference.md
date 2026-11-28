# MEDUSA V4.61.0 — Adaptive Conformal Inference & Long-Run Coverage

## Algorithm
Adaptive Conformal Inference updates the miscoverage level as

`alpha_(t+1) = alpha_t + gamma * (alpha - err_t)`,

where `err_t=1` when the next observation is outside the prediction set and zero otherwise. MEDUSA uses a fixed calibration-score reference to turn each `alpha_t` into a threshold, then updates from the realized score.

## What the guarantee says
The update telescopes:

`sum(err_t)/T = alpha + (alpha_1-alpha_(T+1))/(gamma*T)`.

Thus, for the processed stream while the algorithm follows the update, the observed long-run miscoverage is bounded by the target plus the explicit finite-horizon correction. The module stops when alpha leaves (0,1), and reports the actual processed prefix. This is not a guarantee of conditional coverage at each time, for each subgroup, or after arbitrary modifications. ACI can show oscillations under distribution shifts.

## Reference
Gibbs, I. & Candès, E. (2024). *Conformal Inference for Online Prediction*. Journal of Machine Learning Research 25; PDF: https://www.jmlr.org/papers/volume25/22-1218/22-1218.pdf.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
