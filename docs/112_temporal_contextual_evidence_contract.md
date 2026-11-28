# V4.12.0 — Temporal & Contextual Evidence Contract

## Purpose

The evidence context registry stores **aggregate study strata**, not participant-level rows. It supplements an existing `BiologicalNetworkEvidence` record without rewriting the evidence or its review history.

## Context dimensions

- Taxon: optional local `taxon_id` from `biological_taxa`; a local taxon record is not a live or complete taxonomy mirror.
- Biological location: Organ Atlas `domain_code`, tissue label/ontology identifier, and cell-type label/ontology identifier.
- Age/life stage: a coarse life-stage label plus optional numeric age range and explicit unit.
- Experimental system: in vivo, in vitro, ex vivo, organoid, in silico, mixed, or unknown.
- Temporal design: cross-sectional, longitudinal, repeated cross-sectional, time series, or unknown. This is explicit curator-provided study metadata.
- Intervention: controlled category and optional short label.
- Time: ordered timepoint, time from baseline, follow-up duration, and coarse study-period years.
- Sample size: optional aggregate count only; no participant identifiers or person-level measurements are accepted.

## Integrity rules

1. Each context points to one registered evidence item.
2. Taxon and domain identifiers must exist in local registries.
3. A context domain cannot contradict a non-empty domain annotation on its evidence item.
4. Age and temporal values require explicit units; range end cannot precede range start.
5. Each context has a canonical content digest. Records are append-only.
6. Identical context content for the same evidence item is rejected as a duplicate.
7. Historical evidence remains untouched and may have zero contextual records.

## Interpretation limits

Life-stage labels are not guaranteed to be biologically equivalent between species. Temporal design labels are not inferred from the number of timepoint records. Tissue/cell labels and ontology identifiers remain curated annotations; the software does not validate ontology semantics. Period years and age values are descriptive. No participant-level data, personal identifiers, precise dates of birth, diagnoses, or free-text narratives are collected by this endpoint.
