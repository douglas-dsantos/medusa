# 53 — Evidence Mapping and Causal Language

Every edge stores evidence class, source type/reference, note, optional confidence metadata and causal status. Confidence is a curator-supplied score, not a calibrated probability.

- `association` and `coexpression` are descriptive/statistical relation types; API validation rejects causal labels for them.
- `causal_hypothesis` is a proposed causal interpretation, not demonstrated causality.
- `causal_supported` is reserved for evidence reviewed under a documented causal framework; this API does not independently certify it.
- `experimental`, `curated_database`, `computational`, `literature`, and `hypothesis` describe provenance class, not a universal evidence ranking.

A DOI/PMID/URL/database ID/internal reference is required. The current schema stores one primary evidence reference per edge; richer many-to-many evidence records and review workflows are future work.
