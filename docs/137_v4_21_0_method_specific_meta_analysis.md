# MEDUSA V4.21.0 — Method-Specific Meta-Analysis Foundation

## Purpose and status

V4.21.0 introduces a deliberately narrow, two-stage, generic inverse-variance synthesis runner. It is enabled only after a curator has frozen a preflight package, completed the V4.20.0 human eligibility review, and finalized a protocol-bound analysis plan declaring `meta_analysis_if_eligible` and the selected statistical model.

A completed execution is a statistical meta-analysis of extracted study-level effect estimates. It is not a biological model, evidence of a causal mechanism, a clinical recommendation, or validation of the quality of the primary studies.

## Supported method registry

| Effect measure | Analysis scale | Display scale | V4.21.0 status |
|---|---|---|---|
| `mean_difference` | Additive | Original | Supported |
| `risk_difference` | — | — | Deferred; database constraint migration required |
| `risk_ratio` | Natural log | Exponentiated | Supported |
| `odds_ratio` | Natural log | Exponentiated | Supported |
| `hazard_ratio` | Natural log | Exponentiated | Supported |
| `standardized_mean_difference` | — | — | Not supported |
| `median_difference` | — | — | Not supported |
| `rate_ratio` | — | — | Not supported |

The four supported measures use a generic inverse-variance approach based on study-specific estimates and standard errors. Ratio effects are analyzed on the natural-log scale; estimates and confidence limits are exponentiated for presentation. An effect measure and its interpretation must be selected in the protocol before execution. Risk difference is deferred because the current database-level effect-measure constraint does not yet include it; enabling it requires a coordinated schema migration and database validation.

## Variance rule

This release accepts only a reported confidence interval per result. A reported standard error alone is not sufficient because the source schema does not encode an independently verified SE scale for every measure. A confidence interval must have a declared confidence level `ci_level`, positive width, and an estimate located inside the limits.

For an additive effect, the analysis-scale estimate and bounds remain on the original scale. For a ratio effect, the estimate and bounds are transformed using the natural logarithm. Let `L` and `U` be the lower and upper confidence limits on the analysis scale, and `z` the standard-normal two-sided critical value for the reported interval level. MEDUSA calculates:

\[
SE_i = \frac{U_i-L_i}{2z_{(1+C_i)/2}}
\]

where `C_i` is the confidence level stored as a proportion (for example, `0.95`). The interval must be approximately symmetric around the estimate on the analysis scale. A rounding tolerance of five percent of the interval half-width is used; clearly asymmetric intervals are rejected rather than silently approximated.

This is an explicit normal-approximation derivation from a reported confidence interval. It does not reconstruct variance from sample size, p-values, test statistics, or individual-arm data. The source CI is retained alongside the derived standard error and the variance source is recorded in the output.

## Common-effect inverse-variance model

For each study, `v_i = SE_i^2` and `w_i = 1/v_i`. The common-effect summary is:

\[
\hat\mu = \frac{\sum_i w_i y_i}{\sum_i w_i}, \qquad
SE(\hat\mu)=\sqrt{\frac{1}{\sum_i w_i}}
\]

The model is only run when the finalized plan specifies `fixed_effects`. The output labels the model `common_effect_inverse_variance` and states the common underlying-effect assumption explicitly.

## Random-effects model: DerSimonian-Laird

The V4.21.0 random-effects option uses the DerSimonian-Laird moment estimator. First calculate the common-effect weights and Cochran's Q. Then:

\[
C=\sum_i w_i-\frac{\sum_i w_i^2}{\sum_i w_i}
\]

\[
\hat\tau^2_{DL}=\max\left(0,\frac{Q-(k-1)}{C}\right)
\]

Random-effects weights are:

\[
w_i^*=\frac{1}{v_i+\hat\tau^2_{DL}}
\]

The pooled mean and its standard error are the corresponding weighted mean and inverse-square-root total weight. The confidence interval uses a normal Wald multiplier of 1.959964. It is not a Hartung-Knapp interval and is not a prediction interval.

DerSimonian-Laird is included as a transparent baseline estimator because its calculations are straightforward, not because it is a universally preferred estimator. The current Cochrane Handbook discusses methods such as REML and Paule-Mandel and notes that other estimators can have better statistical properties. V4.21.0 therefore flags this method as restricted and does not present it as the final preferred random-effects method.

## Heterogeneity outputs

The output includes:

- Cochran's `Q`, degrees of freedom (`k - 1`) and the chi-square upper-tail p-value.
- `I² = max(0, (Q - df) / Q) × 100%`, with `I² = 0` when `Q = 0`.
- DerSimonian-Laird `tau²` and `tau` for the random-effects model.
- Study weights and percentages, tied to result and study-unit IDs.

These statistics are descriptive diagnostics of variation; they do not identify why study estimates differ. The Q-test has limited power when the number of studies is small. Model selection must not be based only on a heterogeneity-test p-value. An I-squared threshold is not a universal decision rule.

## Hard eligibility gates

A group is executable only if all of the following are true:

1. The preflight package, selection snapshot, protocol, finalized analysis plan, and evidence-result digests validate.
2. The eligibility review digest is valid and it is bound to the same package digest.
3. The group is a `candidate_for_later_method_specific_review` following human adjudication.
4. At least two results exist and each has a distinct, explicitly identified study unit.
5. Every included unit is adjudicated as independent.
6. Every result has an accepted arm structure (`single_arm` or `multi_arm_no_shared_control`); shared controls and unknown structures are blocked.
7. Every result has `variance_status=reported_ci` and a valid symmetric confidence interval.
8. The effect measure is supported and was declared in the finalized plan.
9. Possible duplicate-result and shared-cohort/dependence preflight warnings affecting the group remain blocking. V4.21.0 does not allow a human review to silently override those flags.
10. The selected method exactly matches the model declared in the plan.
11. The plan prespecifies `select_one_per_study` dependence handling, no unit conversion (or separate incompatible units), and the heterogeneity statistics used by the selected model.

Only one result per study unit is accepted in a given estimand group. Multiple outcomes or contrasts from one study cannot be treated as independent observations by assigning arbitrary identifiers. Shared-control correction and multivariate or multilevel synthesis are not implemented.

## API

`POST /biological-network/evidence-synthesis/eligibility-reviews/{review_id}/execute-meta-analysis`

Example body:

```json
{
  "execution_id": "SYNTH-MA-001",
  "group_id": "G001",
  "method": "common_effect_inverse_variance"
}
```

Allowed `method` values:

- `common_effect_inverse_variance`
- `random_effects_dersimonian_laird`

Execution is restricted to curator/admin roles. The execution record reuses the immutable V4.19.0 execution table and stores package, snapshot, protocol, plan and eligibility-review digest references in its immutable provenance. No database schema migration is required for this release.

## Exclusions and next work

Not implemented: REML, Paule-Mandel, Hartung-Knapp adjustments, prediction intervals, cluster/crossover corrections, multi-arm shared-control corrections, dependent-effect covariance matrices, multilevel or multivariate models, meta-regression, subgroup tests, publication-bias tests, small-study-effect diagnostics, zero-cell count methods, Mantel-Haenszel, Peto, standardized mean difference correction, imputation, unit conversion, or individual-participant-data pooling.

Next methodology work should compare estimators of between-study variance, implement suitable small-sample inference, and build independently verified fixtures. This is a software foundation, not a substitute for a statistician's protocol review.

## Method references

- Deeks JJ, Higgins JPT, Altman DG, et al. Chapter 10: Analysing data and undertaking meta-analyses. *Cochrane Handbook for Systematic Reviews of Interventions*, Version 6.5.1, 2026. https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-10
- Viechtbauer W. `metafor` package documentation: models, effect-size transformations and variance assumptions. https://wviechtb.github.io/metafor/
- DerSimonian R, Laird N. Meta-analysis in clinical trials. *Controlled Clinical Trials*. 1986;7(3):177–188. doi:10.1016/0197-2456(86)90046-2.
