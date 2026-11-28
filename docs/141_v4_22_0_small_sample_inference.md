# MEDUSA V4.22.0 — Small-Sample Random-Effects Inference & Alternative Tau-Squared Estimators

## Purpose and scope

V4.22.0 extends the V4.21.0 generic inverse-variance runner with method choices that are important when the number of independent studies is small. The release remains intentionally narrow: one extracted effect per explicitly adjudicated independent study unit, four effect measures, and a normal-normal univariate random-effects model.

The implementation is not a general-purpose meta-analysis package. It excludes dependent effects, shared-control corrections, multilevel/multivariate models, meta-regression, unit conversion, imputation, sample-size-based variance reconstruction, and clinical use.

## Heterogeneity estimators

The same study-level effects \(y_i\) and within-study variances \(v_i\) are used for all estimators. For a candidate \(\tau^2\), random-effects weights are:

\[
w_i(\tau^2)=\frac{1}{v_i+\tau^2}, \qquad
\hat\mu(\tau^2)=\frac{\sum_i w_i(\tau^2)y_i}{\sum_i w_i(\tau^2)}.
\]

The supported choices are:

- `random_effects_dersimonian_laird`: the familiar one-step moment estimator, retained as a baseline.
- `random_effects_reml`: the non-negative root of the univariate restricted-likelihood score, with a boundary estimate of zero when the score at zero is non-positive.
- `random_effects_paule_mandel`: solves \(Q(\tau^2)=k-1\), with a boundary estimate of zero when \(Q(0)\le k-1\).

These estimators can produce different estimates of between-study variation. No estimator is universally best in every data-generating condition. Current Cochrane guidance describes REML as an available method, notes favorable simulation results for Paule-Mandel in some settings and a recommendation of REML in another broad simulation study; it does not identify a universal winner. The `metafor` documentation also recommends REML generally and notes favorable properties of Paule-Mandel / empirical Bayes estimators for the univariate model.

## Random-effects confidence intervals

For random-effects inference, V4.22.0 supports:

- `hartung_knapp`: \(q_{HK}=\sum_i w_i^*(y_i-\hat\mu)^2/(k-1)\), \(SE_{HK}=\sqrt{q_{HK}/\sum_i w_i^*}\), and a Student-t multiplier with \(k-1\) degrees of freedom.
- `modified_hartung_knapp`: replaces \(q_{HK}\) with \(q^*=\max(1,q_{HK})\), then uses \(SE_{mKH}=\sqrt{q^*/\sum_i w_i^*}\) and the same Student-t multiplier.

The modified method prevents a scale factor below one and avoids intervals that become shorter than the unadjusted random-effects standard error solely because the estimated residual scale is less than one. It can be conservative, particularly with very few studies. Standard HKSJ can also be too wide with two or three studies, and may be too narrow when estimated heterogeneity is zero. The implementation therefore returns the conventional normal-Wald interval as a sensitivity reference, as well as the selected interval and its exact scale factor.

The finalized analysis plan must include exact tokens in `sensitivity_plan` before execution:

- `tau_squared_estimator:der_simonian_laird_moments`
- `tau_squared_estimator:restricted_maximum_likelihood`
- `tau_squared_estimator:paule_mandel_empirical_quadratic`
- `random_effects_inference:hartung_knapp`
- `random_effects_inference:modified_hartung_knapp`
- `prediction_interval:cochrane_simple`

Only the token for the requested choice is required for that execution. This ties the requested estimator and interval procedure to the immutable plan digest instead of allowing post-hoc choices that were not declared.

## Prediction interval

When requested, and when at least five independent studies are available, the implementation calculates the simple 95% prediction interval on the model analysis scale:

\[
\hat\mu \pm t_{k-1,0.975}\sqrt{\hat\tau^2+SE(\hat\mu)^2}.
\]

For ratio measures the endpoints are exponentiated for display. The calculation follows the simple formula described in the current Cochrane Handbook (Chapter 10, section 10.10.4.3). The Handbook emphasizes that prediction intervals depend strongly on a normal distribution of underlying effects and can be spuriously wide or narrow when there are few studies; it encourages use when the number of studies is reasonable, for example five or more, and there is no clear funnel-plot asymmetry. MEDUSA's `k >= 5` threshold is a conservative implementation gate, not proof that the interval is reliable. Even when generated, it is labelled exploratory and must not be interpreted as a guarantee for a future study.

If fewer than five studies are present, the request is recorded but the interval is not generated; the output explains why.

## Heterogeneity outputs

The output keeps two I-squared representations separate:

1. `i_squared_percent`: Cochran-Q definition \(\max(0,(Q-(k-1))/Q)\times100\%\).
2. `i_squared_tau_typical_variance_percent`: \(\hat\tau^2/(\hat\tau^2+SE^2_{typical})\times100\%\), with the typical within-study variance calculated from the fixed inverse-variance weights.

The second form follows the definition documented in the current Cochrane Handbook for REML / DerSimonian-Laird random-effects results. The output does not merge the two labels because readers should be able to identify which definition was used. The Q-based definition is retained for continuity with V4.21.0 and Paule-Mandel comparisons.

## Variance derivation inherited from V4.21.0

Only a reported confidence interval is accepted. The confidence limits are transformed to the analysis scale (log scale for risk ratio, odds ratio and hazard ratio), checked for approximate symmetry around the estimate, and converted to a standard error using the standard-normal critical value corresponding to the source confidence level. Reported standard errors alone are not accepted. This is an approximation and is retained in the result provenance.

## API contract

`POST /biological-network/evidence-synthesis/eligibility-reviews/{review_id}/execute-meta-analysis`

```json
{
  "execution_id": "SYNTH-MA-REML-001",
  "group_id": "G001",
  "method": "random_effects_reml",
  "inference_method": "modified_hartung_knapp",
  "prediction_interval": true
}
```

`inference_method` is optional; random-effects runs default to `modified_hartung_knapp`. The `prediction_interval` flag defaults to `false`. If requested, the plan must declare `prediction_interval` in `heterogeneity_methods` and include `prediction_interval:cochrane_simple` in `sensitivity_plan`.

## Validation design

- Known-answer fixtures for REML and Paule-Mandel under equal within-study variances.
- Numerical reference values for DL, PM and REML from a separate calculation path using statsmodels PM/DL routines and scalar restricted-likelihood optimization.
- HKSJ / modified HKSJ checks for the `q_HK < 1` case.
- Student-t degrees-of-freedom checks.
- Prediction-interval calculation at \(k\ge5\), suppression when \(k<5\), and plan-prespecification guards.
- Full API flow parameterized across common-effect, DL, REML and Paule-Mandel methods.
- Immutable execution records continue to bind the exact plan digest and selected method / inference parameters.

Passing these tests establishes implementation behavior on synthetic fixtures, not coverage guarantees for all real-world meta-analyses. External reference validation and simulation-based operating-characteristic studies remain future work.

## References

1. Deeks JJ, Higgins JPT, Altman DG, McKenzie JE, Veroniki AA, Simmonds M (eds). Chapter 10: Analysing data and undertaking meta-analyses. *Cochrane Handbook for Systematic Reviews of Interventions*, Version 6.5.1, last updated November 2026. Sections 10.10.4.3–10.10.4.5. https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-10
2. Röver C, Knapp G, Friede T. Hartung-Knapp-Sidik-Jonkman approach and its modification for random-effects meta-analysis with few studies. *BMC Medical Research Methodology*. 2015;15:99. https://doi.org/10.1186/s12874-015-0091-1
3. Viechtbauer W. `metafor` package — Some Recommended Practices. https://search.r-project.org/CRAN/refmans/metafor/html/misc-recs.html
4. Langan D, Higgins JPT, Jackson D, Bowden J, Veroniki AA, Kontopantelis E, Viechtbauer W, Simmonds M. A comparison of heterogeneity variance estimators in simulated random-effects meta-analyses. *Research Synthesis Methods*. 2019;10:83–98.
