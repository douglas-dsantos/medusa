# MEDUSA V3.2.3 — Validation Lab

## Purpose

The Validation Lab evaluates already-produced predictions against outcomes in an evaluation partition. It does **not** train a model, choose hyperparameters, create the split, or prove clinical utility by itself.

Current release supports:
- continuous outcomes (`regression`);
- binary outcomes coded exactly `0` and `1` (`binary_classification`);
- internal grouped holdout, using disjoint subject/group identifiers across training, validation, and test partitions;
- external dataset validation, requiring a dataset identifier different from the model's training dataset;
- sample-level and group-level leakage checks using researcher-supplied manifests.

Temporal holdout, nested cross-validation, survival analysis, multiclass classification, time-to-event calibration, and longitudinal mixed-effects models are not implemented in this release.

## Validation lifecycle

1. Register a `ModelVersion` with a `training_dataset_id` and code digest.
2. Register a `ValidationProtocol` before examining the final evaluation results.
3. Declare task type, evaluation dataset, split strategy, evaluation partition, target name, primary metric, secondary metrics, subgroup minimum, event minimums where applicable, threshold(s), bootstrap count, and random seed.
4. Submit predictions and reference outcomes for the declared partition.
5. MEDUSA runs mechanical checks for group disjointness, sample ID disjointness (when sample manifests are supplied), target/forbidden feature names, preprocessing fit partition, model/dataset linkage, and minimum sample requirements.
6. If a critical check fails, the run is recorded as `blocked` without performance metrics.
7. If the data pass leakage checks but fail a predeclared sample minimum, the run is recorded as `insufficient_sample`; metrics remain exploratory and cannot be promoted.
8. Otherwise, the report is `completed`. This status means only that the evaluation routine completed; it does not mean that the model is scientifically valid or clinically ready.

## Metrics

### Regression

- MAE: average absolute prediction error; lower is better.
- RMSE: square-root mean squared error; lower is better and large errors receive more weight.
- R²: proportion of outcome variance explained relative to the mean-only reference; can be negative on held-out data.
- Mean prediction error (`prediction - observed`): direction of average bias.
- Linear calibration slope/intercept from observed outcome regressed on predicted outcome.

If prediction intervals are supplied, MEDUSA reports empirical coverage and mean width. Nominal coverage must be declared separately; empirical coverage alone is not proof of calibrated uncertainty.

### Binary classification

- AUROC: ranking discrimination across thresholds.
- Average precision (AUPRC-related summary): useful when event prevalence is low, but depends on prevalence.
- Brier score: mean squared error of predicted probabilities.
- Calibration intercept and slope on the logit of predicted probability.
- Sensitivity, specificity, PPV, and NPV at the **predeclared** threshold.
- Optional decision curve with net benefit at predeclared thresholds.

The decision curve is descriptive. Its thresholds require a justified context of use and stakeholder input; the metric does not recommend treatment or clinical action.

## Confidence intervals

The engine uses a percentile cluster bootstrap. Rows are resampled by the supplied `group_ids` so repeated observations from the same subject remain clustered. It reports a 95% percentile interval when enough bootstrap replicates are valid and the predeclared minimum number of clusters is met.

The default `min_cluster_count=10` is an engineering guardrail, not a universal statistical rule. It must be chosen before evaluation and justified for the study. Bootstrap intervals do not repair selection bias, confounding, spectrum bias, or an unrepresentative validation cohort.

## Sample-size governance

The protocol requires the researcher to declare `min_sample_size`; binary tasks can also declare minimum positive and negative event counts. MEDUSA does not claim one universal adequate sample size. External validation sample size should be planned around desired precision of key performance estimates, with assumptions stated before results are inspected. The report marks unmet minima as `insufficient_sample`.

## Leakage checks and their limits

The automated checks can detect:
- group IDs repeated across declared partitions;
- sample IDs repeated across declared sample manifests (if supplied);
- evaluation samples/groups not present in the evaluation partition manifest;
- the target name or protocol-forbidden predictors in the declared feature list;
- preprocessing fit outside `training`;
- internal/external dataset declarations inconsistent with the registered model;
- an optional prediction run that is not successful or does not match model version and evaluation dataset.

They cannot prove that every predictor was available at prediction time, that data were not duplicated under different IDs, that data collection was unbiased, or that a feature is not a proxy for the outcome. Human review of cohort construction, chronology, feature engineering, preprocessing code, and outcome ascertainment remains mandatory.

## Data minimization

Raw `y_true`, `y_pred`, sample IDs, and group IDs are not persisted in `validation_runs`. MEDUSA stores aggregate metrics, a structured leakage report, execution metadata, and SHA-256 digests. The API request still carries arrays in memory for the calculation; run this endpoint only on a controlled local/research environment with approved data handling.
