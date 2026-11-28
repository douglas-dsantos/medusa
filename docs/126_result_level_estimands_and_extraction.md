# V4.16.0 — Result-level estimands and extraction contract

Each `BiologicalEvidenceResult` represents one distinct result extracted from a source already represented by `BiologicalNetworkEvidence`. A publication can therefore have multiple primary, secondary, exploratory, or safety results without overwriting the source-level evidence item.

Required extraction fields preserve the result label, source locator, population, exposure/intervention, comparator, outcome, timepoint, analysis population, effect measure, and unit. Ontology system and code are optional as a pair; missing identifiers are surfaced during synthesis-readiness checks rather than inferred from text labels.

Numeric estimates, standard errors, confidence intervals, p-values and sample sizes are stored as reported. CI bounds must be supplied together and ordered. An effect measure marked `not_estimated` cannot carry numeric effect estimates. Ratio/proportion/correlation measures use a dimensionless unit. Binary event counts cannot exceed their stated group denominators.

The stored `input_digest` binds the result extraction to its parent evidence reference, study design, claim scope, contextual evidence digests and result-level fields. Context changes make the result's current digest check fail; users should create a new result extraction rather than edit the historical record.

No unit conversion, effect-size derivation, imputation, variance reconstruction, or duplicate-publication deduplication is performed by this release.
