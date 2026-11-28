# 134 — Synthesis analysis-plan contract

An analysis plan is an immutable declaration tied to one exact protocol version and protocol digest. The submitted plan is required to be `finalized`; draft working documents should be prepared outside the registry until ready to freeze. To alter a finalized plan, create a successor protocol version, document an amendment and submit a new plan.

The plan records:

- intended synthesis approach (`narrative`, `descriptive`, `meta_analysis_if_eligible`, `not_planned`);
- planned effect measures;
- statistical model (`random_effects`, `fixed_effects`, `not_specified`, `not_applicable`);
- heterogeneity methods;
- missing-data strategy and assumptions;
- handling of dependent effects/shared cohorts;
- unit harmonization policy;
- subgroup and sensitivity plans;
- small-study effects and multiplicity considerations;
- planned software and optional code digest.

When `meta_analysis_if_eligible` is selected, the schema requires at least one planned effect measure, a prespecified fixed- or random-effects model, and an explicit heterogeneity strategy. These fields are protocol declarations only. No calculations, transformations, imputations or meta-analysis are run by V4.17.0.
