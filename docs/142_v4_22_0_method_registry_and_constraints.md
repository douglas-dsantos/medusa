# V4.22.0 method registry and constraints

## Supported execution choices

| Model | Method identifier | Between-study variance | Selected CI inference |
|---|---|---|---|
| Common-effect | `common_effect_inverse_variance` | Not estimated | `normal_wald` |
| Random-effects | `random_effects_dersimonian_laird` | DerSimonian-Laird moments | `hartung_knapp` or `modified_hartung_knapp` |
| Random-effects | `random_effects_reml` | REML restricted likelihood | `hartung_knapp` or `modified_hartung_knapp` |
| Random-effects | `random_effects_paule_mandel` | Paule-Mandel empirical quadratic | `hartung_knapp` or `modified_hartung_knapp` |

The conventional normal-Wald random-effects interval is returned for sensitivity comparison, but cannot be selected as the primary random-effects interval in V4.22.0.

## Supported effect measures

- `mean_difference`: additive analysis scale.
- `risk_ratio`, `odds_ratio`, `hazard_ratio`: natural-log analysis scale, exponentiated display scale.

`risk_difference` remains deferred pending a database-level constraint change and migration validation. Standardized mean difference, median difference, rate ratios, correlations and proportions are not supported in this runner.

## Hard gates

- A valid immutable input-package, selection-snapshot, protocol, plan and eligibility-review digest chain.
- A finalized plan declaring `meta_analysis_if_eligible` and the selected model.
- Exactly one distinct result per adjudicated independent study unit.
- No unresolved shared-cohort / duplicate-result preflight warning affecting the group.
- No shared control or unknown arm structure.
- Only CI-derived standard errors from approximately symmetric CIs on the analysis scale.
- The selected tau-squared estimator and small-sample inference procedure must be predeclared in the plan's `sensitivity_plan`.
- A requested prediction interval must be predeclared in the sensitivity plan and in `heterogeneity_methods`; it is only generated when at least five independent studies are available.

## Deliberate non-features

No dependent-effect covariance, robust variance estimation, multi-level/multivariate model, participant-level pooling, multi-arm shared-control adjustment, meta-regression, subgroup inferential tests, publication-bias test, small-study-effect test, imputation, unit conversion, zero-cell correction, or risk-difference implementation.
