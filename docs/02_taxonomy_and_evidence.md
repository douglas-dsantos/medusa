# Aging Taxonomy and Evidence Registry

## Canonical reference framework

Use the 12 hallmarks described by López-Otín et al. (Cell, 2023) as a **canonical organizing taxonomy**, not as 12 diagnoses, 12 independent pathways, or 12 directly measurable scores:

1. Genomic instability
2. Telomere attrition
3. Epigenetic alterations
4. Loss of proteostasis
5. Disabled macroautophagy
6. Deregulated nutrient-sensing
7. Mitochondrial dysfunction
8. Cellular senescence
9. Stem-cell exhaustion
10. Altered intercellular communication
11. Chronic inflammation
12. Dysbiosis

The framework's three stated premises are age-associated manifestation, experimental acceleration when accentuated, and possible deceleration when attenuated. Evidence must be attached to each specific claim, organism, tissue, method, and outcome.

## Candidate extensions and context variables

Keep these outside the canonical 12 until their status is resolved in the literature:

- `EXT-AGE-01`: extracellular-matrix remodeling. A 2025 precision-geromedicine review argues for treating ECM changes as an additional hallmark; a 2026 review discusses ECM remodeling as a candidate process without promoting it to a new hallmark. MEDUSA records this disagreement rather than declaring consensus.
- `EXT-AGE-02`: RNA-processing defects. Track as a candidate mechanism when measured and relevant; do not call it a canonical hallmark by default.
- `CTX-01`: psychosocial isolation and social context. Record as a contextual exposure/determinant that may influence health trajectories. One 2025 review argues for broader hallmark status, but MEDUSA will not reclassify it as a universally accepted molecular hallmark.

## Complementary health-system dimensions

The 2023 Hallmarks review also discusses health-related organization, homeostasis, and adaptive responses to stress. Represent these as cross-cutting system properties:

- `SYS-01` spatial compartmentalization/barrier integrity;
- `SYS-02` homeostatic maintenance and feedback integration;
- `SYS-03` response to perturbation, repair, and resilience.

These are not added to the 12-item canonical hallmark list.

## Evidence levels (internal organizational scheme; not a validated clinical scale)

- E0: theoretical hypothesis.
- E1: observational association.
- E2: experimental evidence in cells or ex vivo systems.
- E3: experimental evidence in animal models.
- E4: human observational evidence.
- E5: human interventional evidence in a defined context.
- E6: independently replicated evidence with validated context of use.

Do not use a single evidence level for a broad mechanism. A claim about a particular tissue, model, assay, and outcome receives its own record.

## Biomarker status

Every biomarker must specify:
- intended context of use;
- specimen and tissue relevance;
- analytical validity (precision, reproducibility, detection limits);
- clinical/biological validity (relationship to target construct or outcome);
- generalizability and subgroup performance;
- sensitivity to confounding and batch effects;
- longitudinal responsiveness;
- whether it is exploratory, predictive, prognostic, pharmacodynamic, or a candidate surrogate.

No biomarker becomes a surrogate endpoint solely because it correlates with chronological age. A 2024 *Nature Medicine* review notes the lack of consensus on biomarker validation and highlights comparability and generalizability challenges.
