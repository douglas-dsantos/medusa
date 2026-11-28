# 108 — Context ontology mapping contract

Mappings are immutable curator-authored cross-references with `mapping_kind` = `tissue`, `cell_type` or `life_stage`.

Each mapping includes source/target namespace and identifier, source/target labels, relation (`exact`, `narrower`, `broader`, `related`), taxon scope where applicable, source reference and a canonical digest. Life-stage mappings require a registered `taxon_id` because life-stage labels are species-dependent.

Mappings begin with review state `pending`. A curator/admin other than the mapping author records `accepted`, `rejected` or `needs_revision`. The latest review is authoritative for comparability. Review history is append-only; no prior review is overwritten.

Only an accepted mapping is considered by the cohort comparability evaluator. `exact` can support direct term alignment in the evaluated namespace; non-exact relations retain a partial-comparability warning. Labels that match lexically without an accepted identifier mapping remain lexical hints only.

This release stores curated cross-references; it does not download ontology files or perform remote accession existence checks. The source and target identifiers must be reviewed against their originating ontology release before acceptance.
