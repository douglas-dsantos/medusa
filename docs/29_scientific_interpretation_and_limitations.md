# Scientific Interpretation and Limits — V3.3.0

## Why there is no biological-age clock yet

A clock is a model tied to a target construct and intended use. Predicting chronological age, predicting future morbidity/mortality, measuring pace of change, and monitoring response to an intervention are different tasks. Performance on one task does not validate the others.

A 2026 Nature Aging perspective on organ-specific clocks emphasizes longitudinal tracking, organ-specific biomarkers, and reference ranges for organ-age gaps. A 2026 critical review of tissue/organ molecular clocks further explains that predicted ages may reflect different biological sources, cellular composition, systemic signals, disease remodeling, technical factors, and modeling choices; age prediction alone does not establish organ attribution or functional relevance. Therefore, V3.3.0 provides no numeric organ-age output.

## Age Engine

The Age Engine is not a clock. It computes a cross-sectional Spearman association between one registered organism-scale chronological-age variable and selected feature variables. It does not adjust for confounding, infer causality, predict future outcomes, estimate age acceleration, or establish biological aging rate. It rejects repeat visits for the selected variables because repeated observations require a longitudinal model and cluster-aware inference.

## Molecular Engine

This engine returns univariate distribution summaries. It does not map a variable to a pathway or infer pathway activity from a biomarker. Molecular feature names, units, assay properties, detection limits, normalization, and batch effects remain essential context not captured by a mean/median alone.

## Cell Engine

Cell-composition diversity summaries are mathematical descriptions of a declared composition. Shannon entropy and Simpson diversity depend on the set of categories, sampling process, and measurement platform. They are not universal cell-health, senescence, stemness, or regenerative-capacity scores.

## Tissue Engine

A slope in a measured tissue-scale variable is only a descriptive within-subject trend. It is not a validated pace-of-aging biomarker. Same-day replicates are averaged, and trend summaries are reported separately by measurement unit. No histology or image analysis is implemented in V3.3.0.

## Organ Engine

The reported `coverage_fraction` indicates how many of the five represented biological measurement scales are present among selected measurements. It does not quantify organ health, severity, completeness, or age.

## Network Engine

Cross-sectional pairwise correlation does not establish direction, temporal precedence, mediation, shared causation, or an inter-organ mechanism. The network engine explicitly emits no causal edges. Repeated observations are rejected; longitudinal network models are future work.

## Causal Engine

The causal module validates the formal structure of a user-proposed DAG and whether documentation fields are present. It does not identify adjustment sets, test unmeasured-confounding assumptions, estimate effects, or establish causal identification. Every proposed causal design still requires expert review and a study-specific plan.

## Current external literature

1. Zalesky A, Wen J, Tian YE. *From whole-body to organ-specific biological age clocks*. Nature Aging. 2026. DOI: 10.1038/s43587-026-01113-2.
2. *Tissue- and Organ-Related Molecular Aging Clocks: Measurement, Interpretation, and Translational Validation*. Aging and Disease. Published 26 October 2026. DOI: 10.14336/AD.2026.1010.
3. *Validation of biomarkers of aging*. Nature Medicine. 2024;30:360–372. DOI: 10.1038/s41591-023-02784-9.
4. *Think before you fit: Parameter identifiability, sensitivity and uncertainty in systems biology models*. Current Opinion in Systems Biology. 2025;42:100563. DOI: 10.1016/j.coisb.2025.100563.
5. *Biological aging clocks as biomarkers of human aging: Biological basis, methodological design, and epidemiological implications*. 2026. DOI: 10.1016/j.ric.2026.100053.

These are reviews/perspectives used to guide the architecture; they do not validate MEDUSA's engines.
