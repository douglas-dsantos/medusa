# MEDUSA V3.3.0 — Biological Intelligence Foundation

## 1. Purpose

V3.3.0 establishes the first executable layer of the seven biological-intelligence modules. The release is deliberately descriptive and exploratory. It does not estimate a universal biological age, organ age, rejuvenation score, treatment response, or causal effect.

All analyses in this release are restricted to an approved synthetic dataset and measurements whose quality status is `valid` and provenance is `observed` or `derived`. Estimated/simulated outputs are excluded from these first engines to avoid circularly analyzing model outputs as if they were observations.

## 2. Scientific design principles

1. **Task-bound interpretation.** Every engine has a defined question and output. A result from one engine is not interchangeable with a result from another.
2. **Multiple biological scales.** Molecular, cellular, tissue, organ, system, and organism data are kept distinct.
3. **Longitudinal where appropriate.** Repeated measures are only summarized with methods whose assumptions are documented. The age and network engines in this release are cross-sectional and reject repeated visits for their selected variables.
4. **No universal aging score.** Domain coverage is a data-availability description, not a measure of health.
5. **No causal overstatement.** Correlation is not a causal edge. The causal engine checks the completeness of a proposed DAG and its documentation but does not estimate effects.
6. **Uncertainty and context.** Sample counts, units, provenance, and limitations accompany output.
7. **Reproducible records.** Every execution stores the selected measurement IDs, parameters, engine version, input digest, report digest, actor, and timestamp.

## 3. Seven engines

| Engine | V3.3.0 implementation | Explicit non-goal |
|---|---|---|
| Age | Cross-sectional Spearman association between chronological age and selected variables | Biological-age or organ-age clock |
| Molecular | Per-variable distribution summaries for molecular-scale measurements | Pathway activation or mechanistic inference |
| Cell | Per-variable summaries; optional Shannon/Simpson summaries for explicitly declared compositions | Cell identity, senescence, stemness, or cell health classifier |
| Tissue | Per-variable summaries and descriptive within-subject slopes by unit | Histological grading or proof of regeneration |
| Organ | Coverage of molecular/cellular/tissue/organ/system measurement scales for a specified domain | Composite organ-health score or age gap |
| Network | Cross-sectional pairwise Spearman associations, matched by subject and collection date; BH q-values | Directed inter-organ mechanism or causal network |
| Causal | DAG structural validation and a human-review readiness checklist | Causal effect estimation or automatic identification of a valid adjustment set |

## 4. Scientific mapping to the six supplied books

- **McDonald, Biology of Aging, 2nd ed. (2019):** biological aging varies among individuals; cross-sectional averages do not directly describe individual trajectories; chapter 2 discusses the difficulty of establishing individual biomarkers. This supports the separation between cross-sectional age association and longitudinal monitoring.
- **Hall & Hall, Guyton and Hall Textbook of Medical Physiology, 15th ed. (2026):** homeostasis depends on integrated cellular, tissue, organ, nervous, hormonal, and local control systems; compensations may preserve a variable while creating long-term trade-offs. This motivates domain-specific summaries and a separate network engine.
- **Alberts et al., Molecular Biology of the Cell, 7th ed. (2022):** cell behavior can be stochastic and heterogeneous even under similar network structures. V3.3.0 therefore does not infer a uniform cell state from a small number of population-level variables.
- **Nelson, Cox & Hoskins, Lehninger Principles of Biochemistry, 8th ed. (2021):** mitochondria participate in oxidative phosphorylation and several other cellular functions, including metabolism and apoptosis. The molecular engine reports measured variables separately rather than compressing them into one generic mitochondrial score.
- **Atala et al., Principles of Regenerative Medicine, 3rd ed. (2019):** cell behavior depends on extracellular matrix, biomaterials, signaling, biocompatibility, and safety characterization. The tissue engine reports measured features and does not infer regeneration or tissue reconstruction.
- **Klipp et al., Systems Biology: A Textbook (2009):** systems biology uses dynamic models, network structure, model fitting, parameter estimation, stochastic systems, and high-throughput data analysis. This release adds only early descriptive network and DAG scaffolding; dynamic parameterized mechanistic models are deferred.

The books are foundational textbooks, not a current systematic review. Current claims about biological-age clocks and organ attribution require recent primary studies and reviews in addition to the books.

## 5. Data contracts

Every run must reference:
- one approved dataset with `source_type='synthetic'`;
- one or more unique `measurement_id` values;
- measurements belonging to that same dataset;
- measurements with `quality_status='valid'`;
- `observed` or `derived` provenance only;
- variable definitions that provide a biological scale.

The API rejects non-synthetic data, missing measurement IDs, mismatched datasets, invalid quality, and estimated/simulated inputs.

## 6. Execution and persistence

`POST /intelligence-runs` accepts the engine name, dataset, measurement IDs, and parameters. The resulting `intelligence_reports` row is append-only. The `input_digest` hashes the canonicalized selected inputs and parameters. The `report_digest` hashes the input digest, status, and report content. Identical re-runs can share the same content digest while retaining distinct run IDs and audit events.

## 7. Interpretation policy

- Correlation with chronological age is not a biological age estimate.
- A higher diversity index is not necessarily healthier tissue.
- A greater number of measured scales is not a better-functioning organ.
- A positive cross-domain correlation is not an inter-organ causal mechanism.
- A structurally complete DAG is not proof of causal identification.
- A within-subject slope is a descriptive rate of change in the measured variable, not a validated rate-of-aging measure.

## 8. Release boundary

V3.3.0 is an engineering/scientific research prototype. It is not a medical device, clinical decision-support tool, diagnostic tool, or therapy recommendation system. The synthetic demo values are invented and must never be compared with clinical reference ranges.
