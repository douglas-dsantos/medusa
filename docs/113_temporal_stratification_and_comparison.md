# V4.12.0 — Temporal Stratification & Contextual Comparison

## API

- `POST /biological-network/evidence/{evidence_id}/contexts` adds one immutable aggregate study context.
- `GET /biological-network/evidence/{evidence_id}/contexts` returns contexts ordered by timepoint.
- `POST /biological-network/contextual-evidence/stratify` creates a read-only descriptive stratification response.
- `POST /biological-network/contextual-evidence/assessments` stores an immutable assessment (curator/admin only).
- `GET /biological-network/contextual-evidence/assessments/{assessment_id}` verifies and returns the report digest.

## Stratification dimensions

Supported grouping dimensions include taxon, organ domain, tissue, cell type, life stage, age unit, study population, intervention category, time unit, study design, claim scope, and mechanism code.

Filters are applied before grouping where they are directly indexable; mechanism-code membership is checked against JSON evidence annotations after a bounded query. The report records the number of context records, distinct evidence items, strata, and evidence items represented at multiple ordered timepoints. Reaching the query record cap sets `scope_may_be_truncated=true` and status `warning`.

## No automatic pooling

- Contexts are grouped by explicitly selected dimensions.
- Sample sizes are not added together: cohorts or specimens may overlap across contexts.
- If taxon, tissue, cell type, life stage, population or study design varies, those differences are surfaced descriptively.
- A timepoint sequence only means that ordered records exist. It is counted as a longitudinal series only when `temporal_design=longitudinal` is explicitly declared and taxon, domain, tissue, cell type, study population, intervention category and time unit are stable across the sequence. Repeated cross-sectional or unknown designs are not labelled longitudinal. No trajectory, rate of ageing, intervention effect, or causal pathway is calculated.
- This release does not run meta-analysis, estimate I-squared, test statistical heterogeneity, or infer causal relationships.

## Provenance

Each context is bound to the parent evidence ID and a SHA-256 content digest. Mechanism maps, network snapshots and non-executable hypothesis candidate review context include these context records/digests when present. Historical records without contexts remain valid and visibly uncontextualized.
