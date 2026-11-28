# Validation Plan and Release Gates

## Validation layers

### A. Data validation
- schema/type/unit checks;
- range and temporal consistency checks defined by the protocol;
- duplicate detection;
- specimen, method, and source provenance;
- missingness analysis;
- batch/site/platform effects;
- permission and consent/base-legal-basis checks.

### B. Analytical validation
- assay precision and reproducibility;
- repeatability and inter-laboratory comparability where relevant;
- limit of detection/quantification where relevant;
- processing and normalization reproducibility.

### C. Model validation
For continuous outputs: MAE, RMSE, residual analysis, calibration, prediction intervals, and error by subgroup.  
For classification: sensitivity, specificity, AUROC, AUPRC under class imbalance, calibration, and confusion matrix.  
For longitudinal models: within-person stability, temporal generalization, missing-data sensitivity, and responsiveness to change.

### D. External validation and utility
- independent cohort or institution;
- temporal validation;
- different relevant populations and measurement platforms;
- subgroup fairness/performance;
- prospective evaluation if a future clinical-use claim is contemplated.

## Anti-leakage policy

Split by participant, not by row, when repeated observations from the same participant could cross partitions. Where appropriate, reserve a site or time period for external validation. All preprocessing must be fitted on training data only.

## Release gates

- `G0 — Scope`: intended use and protocol approved.
- `G1 — Data integrity`: provenance, permissions, and quality acceptable.
- `G2 — Analytical validity`: methods and processing reproducible.
- `G3 — Model validity`: internal validation, uncertainty, and failure modes documented.
- `G4 — External validity`: independent validation and subgroup assessment complete.
- `G5 — Utility/safety`: real-world benefit/risk demonstrated for the intended context, with regulatory and ethical approvals where required.

Failure at a gate blocks promotion. A good training metric is not a release criterion by itself.

## MEDUSA-001 initial study

Retrospective, non-interventional computational validation using authorized public or properly governed pseudonymized data. Begin with synthetic data to test the software contract. The real dataset and domains must be selected only after assessing data availability, methods, permissions, representativeness, and outcome definitions. Do not begin with a rejuvenation intervention or a universal aging score.
