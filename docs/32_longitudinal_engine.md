# MEDUSA V3.3.1 — Longitudinal Engine

**Engine name:** `longitudinal`  
**Engine version:** `0.1.0`  
**Release:** MEDUSA `3.3.1`  
**Scope:** research-only descriptive analysis of repeated numeric measurements from the same participant  
**Data policy:** approved synthetic datasets only in this release

## 1. Scientific purpose

The Longitudinal Engine describes how a registered numeric variable changes within each participant over observed calendar time. It complements the V3.3.0 cross-sectional Age and Network engines, which reject repeated visits for their own analyses.

The engine does **not** estimate biological age, organ age, an aging rate, health status, regeneration, intervention response, or a causal effect. A positive or negative slope has no universal health meaning; direction must be interpreted only with a variable-specific, independently justified context.

## 2. Literature foundation

### From the supplied books

- McDonald, *Biology of Aging*, 2nd ed., Chapter 2 (especially the discussion of longitudinal studies, pp. 44–48): longitudinal studies collect measurements from the same person across years. The text also cautions that even long-running longitudinal work did not, by itself, identify a universal biomarker of aging; aging patterns are highly individualized and may differ among organ systems within the same person. The MEDUSA engine therefore describes observed trajectories without labeling their slope an aging rate.
- Hall & Hall, *Guyton and Hall Textbook of Medical Physiology*, 15th ed., Chapter 1: physiological function is maintained through integrated homeostatic feedback and compensatory mechanisms. A trend in one measurement cannot be interpreted in isolation from physiology or other systems.
- Alberts et al., *Molecular Biology of the Cell*, 7th ed., Chapter 8: cellular behaviors and molecular circuits exhibit stochastic variability. Repeated population-level measurements should not be mistaken for identical trajectories in every cell.
- McDonald, Chapter 1, and Klipp et al., *Systems Biology: A Textbook*: quantitative and systems approaches should combine observations with explicit mathematical models. More complex dynamics should only be fitted when the data can support the model and its parameters.
- Atala et al., *Principles of Regenerative Medicine*, 3rd ed.: functional restoration is a distinct evaluation target in regenerative research. A change in a numeric marker is not, by itself, proof of functional tissue restoration.

## 3. Input contract

The engine receives measurement records selected through the existing `/intelligence-runs` endpoint.

Required parameters:

```json
{
  "variable_codes": ["SYN_TISSUE_X"]
}
```

Optional parameters:

| Parameter | Default | Allowed range | Purpose |
|---|---:|---:|---|
| `minimum_distinct_timepoints` | 3 | 3–50 | Minimum unique calendar dates per participant |
| `minimum_span_days` | 0 | 0–36,500 | Optional minimum follow-up duration |
| `bootstrap_replicates` | 2,000 | 200–10,000 | Number of participant-cluster bootstrap resamples |
| `bootstrap_seed` | 2026 | 0–4,294,967,295 | Reproducible bootstrap seed |

A maximum of 20 distinct variable codes is accepted per run. Each variable must have exactly one unit and one biological domain in the selected input. Different variables can use different units because they are summarized separately.

Only `quality_status='valid'` and `provenance IN ('observed','derived')` are accepted by the common V3.3.0/V3.3.1 intelligence-service gate. Non-synthetic datasets remain blocked by the application policy.

## 4. Time and replicate handling

1. Time is expressed as elapsed UTC calendar days since each participant's first observation for that variable.
2. The UTC calendar date is used as the time unit; timezone-aware timestamps are normalized to UTC and naive SQLite timestamps are treated as UTC by the shared service. Measurements from the same participant, variable, and date are treated as same-day replicates.
3. Same-day replicates are averaged arithmetically before fitting the trajectory; raw measurement count and number of aggregated replicates remain in the report.
4. Actual elapsed day intervals are retained. Irregularly spaced visits are not converted into equally spaced waves.
5. Same-day averaging is provisional: the current schema has no visit or replicate-group identifier, so the engine cannot determine whether same-day values are technical replicates or distinct within-day biological visits.
6. There is no imputation, interpolation, smoothing, or extrapolation.
7. A missing row does not tell the engine whether a visit was scheduled, missed, or never intended. Missingness mechanisms and dropout therefore cannot be inferred from this table alone.

## 5. Statistical method

For each participant and variable, after same-day replicate aggregation, the engine fits a simple ordinary least-squares line:

\[
 y_{ij} = \alpha_i + \beta_i t_{ij} + \epsilon_{ij}
\]

where:

- \(y_{ij}\) is the observed value for participant \(i\) at visit \(j\);
- \(t_{ij}\) is elapsed calendar days since that participant's first recorded observation;
- \(\alpha_i\) is the participant-specific intercept;
- \(\beta_i\) is a participant-specific descriptive slope in `variable_unit/day`;
- \(\epsilon_{ij}\) is the residual.

The report also provides first-to-last observed change, baseline and latest values, follow-up span, number of distinct dates, replicate counts, and descriptive \(R^2\).

The engine does not pool all rows as independent participants. Each participant contributes at most one slope per variable to the cohort summary. It reports the distribution of those participant-level slopes.

### Cohort bootstrap

When at least five participants have an estimable slope, the engine calculates a percentile interval for the cohort median slope by resampling participants (clusters), not visits. The default is 2,000 resamples with a recorded seed. This is a prototype descriptive interval; the five-participant threshold is a software rule, not a statistically justified sample-size calculation or validation criterion.

When fewer than five participants have an estimable slope, the interval is omitted. Individual participant slopes may still be reported when the required within-participant timepoints exist.

### Per-participant slope interval

A nominal 95% OLS t interval is included only when a positive finite slope standard error is available. It is conditional on the linearity and independent, homoscedastic residual assumptions of the fitted OLS model. It is not corrected for serial correlation, time-varying confounding, or measurement-method drift. It is therefore a provisional descriptive statistic, not a clinical confidence statement.

## 6. Report semantics

Each feature includes:

- `subject_count_with_any_measurement`;
- `subject_count_with_estimable_trajectory`;
- all participant trajectory records, including those marked insufficient;
- slope distribution per day and per 30 days;
- bootstrap interval per day and per 30 days, when the minimum is met;
- an explicit inference level and limitations.

Possible feature statuses:

- `descriptive_cohort_summary`: at least two participants have estimable trajectories;
- `individual_only`: exactly one participant has an estimable trajectory;
- `insufficient_longitudinal_data`: no participant has an estimable trajectory.

A participant may have:

- `descriptive_linear_trajectory`;
- `insufficient_timepoints`;
- `insufficient_follow_up_span`;
- `non_estimable`.

At the persisted report level, `run_status='insufficient_sample'` is set when none of the requested variables has an estimable participant trajectory. Otherwise the run is `completed`; that status describes execution, not scientific validity.

## 7. Known limitations

- A straight line may poorly describe nonlinear, episodic, threshold, or seasonal biology.
- The current model does not estimate a population-average mixed-effects trajectory or random effects.
- The current engine does not model within-participant serial correlation.
- No adjustment is made for time-varying covariates, medications, interventions, acute illnesses, environment, or measurement-method changes.
- Informative dropout, missing-not-at-random processes, and survival-related selection cannot be assessed from the supplied measurement rows alone.
- Same-day arithmetic averaging is a provisional software rule, not a validated assay-replicate model; a future visit/replicate-group identifier is required to distinguish technical replicates from different within-day biological observations.
- UTC calendar-day resolution is not suitable for fast cellular/molecular time-course analyses or studies requiring intraday/circadian timing.
- Unit consistency is checked as exact string identity; automatic unit conversion is not performed.
- It does not infer whether a rising or falling value is favorable.
- It does not estimate a biological aging rate or validate an aging biomarker.

## 8. Next analytical steps (not implemented in this release)

Before fitting mixed-effects or mechanistic models, the MEDUSA program should define the estimand, visit structure, covariates, missing-data strategy, and sample-size rationale. Candidate methods include linear/nonlinear mixed-effects models, generalized estimating equations, generalized additive mixed models, functional data analysis, and state-space models, depending on outcome type and design. Multiple imputation, if later needed, must preserve participant clustering and be compatible with the substantive analysis model.

Mechanistic ODE models belong to a later Systems Dynamics milestone and require structural/practical identifiability, sensitivity, uncertainty, and external data checks before parameter interpretation.
