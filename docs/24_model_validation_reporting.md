# Reporting and risk-of-bias alignment

MEDUSA uses external methodological guidance as a reference, not as a substitute for peer review, ethics review, or regulator assessment.

## TRIPOD+AI

TRIPOD+AI is a reporting guideline for prediction model studies using regression or machine-learning methods. MEDUSA's protocol and report fields support parts of transparent reporting: objective, target/outcome, population/dataset, split strategy, model/version, evaluation metrics, calibration, discrimination, sample size, and reproducibility metadata.

A generated MEDUSA report is **not** a TRIPOD+AI-compliant manuscript by itself. Authors must complete the full current checklist, including setting, participant flow, missing data, predictor/outcome definitions, model development details, model specification, and limitations.

Reference: Collins GS et al. (2024). *TRIPOD+AI statement: updated guidance for reporting clinical prediction models that use regression or machine learning methods*. BMJ 385:e078378. DOI: 10.1136/bmj-2023-078378.

## PROBAST+AI

PROBAST+AI is a tool for assessing quality, risk of bias, and applicability of prediction model studies. It is a human appraisal framework, not a numerical performance metric and not something MEDUSA can infer automatically from an AUROC or MAE.

A reviewer should assess its relevant domains, including participants/data sources, predictors, outcome, and analysis, and document applicability to the intended context. MEDUSA V3.2.3 does not automate PROBAST+AI ratings.

Reference: Moons KGM et al. (2025). *PROBAST+AI: an updated quality, risk of bias, and applicability assessment tool for prediction models using regression or artificial intelligence methods*. BMJ 388:e082505. DOI: 10.1136/bmj-2024-082505.

## External validation

External validation means evaluating predictions in a different but relevant dataset from the one used for model development. The target dataset should represent the intended population and setting. Performance should include overall fit, calibration, discrimination, and subgroup assessment where appropriate. If predictions are to guide decisions, clinical utility such as net benefit may be relevant after thresholds are justified.

Reference: *Evaluation of clinical prediction models (part 2): how to undertake an external validation study*. BMJ 2024;384:e074820. DOI: 10.1136/bmj-2023-074820.

## External validation sample size

Rules of thumb such as 100 events and 100 non-events are not a universal guarantee of precision. Sample size depends on prevalence, predicted-risk distribution, expected performance, and the precision desired for calibration, discrimination, overall fit, and net benefit. MEDUSA's predeclared minimums are workflow checks, not substitutes for a formal sample-size calculation.

Reference: *Evaluation of clinical prediction models (part 3): calculating the sample size required for an external validation study*. BMJ 2024;384:e074821. DOI: 10.1136/bmj-2023-074821.
