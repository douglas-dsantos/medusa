# 110 — Cohort context comparability method

The assessment compares evidence pairs and their aggregate contexts. It evaluates taxon, accepted tissue/cell cross-references, life-stage context, approximate age-range overlap, study population, temporal design, intervention category, study design, claim scope and evidence class.

Status meanings:

- `contextually_comparable`: all evaluated context dimensions and evidence-level descriptors match; this is still not statistical equivalence or a pooling authorization.
- `partially_contextually_comparable`: one or more dimensions are unknown/different, a comparison is cross-species, only lexical matching is available, a non-exact mapping is used, or a result was capped.
- `contextually_not_comparable`: tissue/cell terms differ without accepted cross-reference in the compared context pairs.
- `insufficient_context`: at least one evidence item has no context records.

Cross-species comparisons always carry an explicit warning and remain partial. Ontology matching does not establish orthology or physiological equivalence. Age values in supported units are normalized to approximate years only to inspect range overlap; this is not a biological age conversion.

For each pair, the report may show aggregate baseline-to-completed attrition differences and per-variable missingness-rate percentage-point differences when matching variables and denominators are available. These comparisons are descriptive only. No attrition thresholds, missingness mechanisms, weights or pooled sample sizes are inferred.

Limits: at most 500 context records are loaded per assessment, at most 10 contexts per evidence item participate in pairwise context matching, and at most 10 cohort-flow records per evidence item are compared. Hitting a cap sets `scope_may_be_truncated` and prevents an unqualified comparable status.
