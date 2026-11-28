# V4.16.0 — Synthesis-readiness screen

`POST /biological-network/evidence-synthesis/readiness` compares 2–30 selected result records. It checks the declared outcome ontology, effect measure, units, taxon, timepoint, exposure/intervention, comparator, analysis population, parent study designs, sample-size availability, estimate availability, and appraisal-link integrity.

Status meanings:

- `candidate_for_human_synthesis_review`: the declared dimensions match and each result has a valid appraisal link. Human protocol-level review is still mandatory.
- `partially_comparable`: some dimensions are missing or heterogeneous and need human review.
- `not_comparable`: one or more key declared estimand dimensions conflict.
- `insufficient_information`: a necessary result estimate or other required information is unavailable without a definitive incompatible value.

The screen does not create a synthesis dataset, calculate pooled estimates, select a statistical model, run a meta-analysis, impute missing data, infer causal effects, or grade certainty of evidence. Units must match exactly; no automatic conversion is available in V4.16.0. Different follow-up times are treated as different declared estimands.

Study-design heterogeneity is reported as a warning rather than collapsed into a score. Missing or unknown analysis-population metadata is likewise surfaced. All assessment outputs are immutable and digest-bound.
