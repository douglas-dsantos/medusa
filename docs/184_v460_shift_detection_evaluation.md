# MEDUSA V4.60.0 — Distribution-Shift Detection & Delay Evaluation

## Purpose
This module evaluates a fixed-reference conformal test-martingale stream using operational metrics: empirical false-alarm probability, detection probability after a declared change point, pre-change alarms, conditional detection delay, and right-censoring.

## Synthetic pilot
A helper generates uniform p-values under the null and Beta(0.35, 1) p-values after a simulated change. The latter are an alternative data generator; they are not a proof that a real conformal provider is conditionally valid. All detection metrics are descriptive with finite Monte Carlo uncertainty.

## Interpretation
A low empirical false-alarm rate in a small simulation does not establish the theorem. Type-I validity derives from the upstream conditional-superuniform p-values and e-process construction. Detection delay depends on the chosen betting fraction, reference calibration, effect size, horizon, and shift type. Both abrupt and gradual shifts should be studied; this pilot uses an abrupt change.

## Reference
Shaer et al. (2026), ICML/PMLR 306, fixed-reference conditional conformal test martingales.


## Validation scope
This release was tested with deterministic synthetic fixtures. No clinical use or production evidence pooling is authorized.
