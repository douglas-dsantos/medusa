# V4.21.0 method registry and implementation constraints

## Supported input shape

The runner reads only the frozen synthesis-package fields already materialized by V4.18.0:

- `result_id`
- `effect.measure`, `effect.estimate`, `effect.ci_lower`, `effect.ci_upper`, `effect.ci_level`, `effect.unit`
- package estimand-group dimensions and result membership

It does not read participant-level records or calculate study effects from arm-level counts/means.

## Supported scale transforms

The additive measure (`mean_difference`) remain on their recorded scale. Ratio measures (`risk_ratio`, `odds_ratio`, `hazard_ratio`) require strictly positive point and interval estimates and are analyzed as their natural logarithms. No continuity correction or zero-cell correction is introduced.

## Analysis methods

The method registry is versioned as `1.0.0`:

- `common_effect_inverse_variance`
- `random_effects_dersimonian_laird`

Both use inverse within-study variance weights. The common-effect model assumes a single common underlying effect. The random-effects model assumes a distribution of study-specific true effects and estimates its variance by the DerSimonian-Laird method of moments.

## Known numerical limitations

- Confidence-interval-to-standard-error conversion uses a normal critical value, even where a primary paper may have used a t distribution or another interval construction. The method is only accepted when the confidence interval is sufficiently symmetric on the analysis scale.
- Reported confidence-interval limits may be rounded. The implementation permits at most five percent of the interval half-width as a midpoint discrepancy.
- The random-effects pooled confidence interval uses a normal Wald approximation; it does not account fully for uncertainty in the estimated between-study variance.
- With few studies, `tau²`, `I²` and the random-effects mean can be highly uncertain. No prediction interval is emitted.
- `I²` and Q do not determine clinical or biological importance or identify sources of heterogeneity.
- `risk_difference` is deferred until a coordinated database constraint migration is implemented and validated.
- The generic inverse-variance pathway does not implement event-count methods for sparse binary data.

## Execution immutability

New meta-analysis executions are stored in `biological_evidence_synthesis_executions`. The method identifier distinguishes them from the V4.19 descriptive method. `parameters_json` records the eligibility-review identifier and digest, selected group, variance derivation, CI method, estimator, unit-conversion and imputation flags. `output_digest` hashes the complete deterministic output.

No new table or column was needed; the V4.19 table already has method, method version, parameters, software, output and provenance columns. The Alembic head remains `0033_synthesis_eligibility_adjudication`.
