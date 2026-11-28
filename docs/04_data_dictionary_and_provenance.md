# Data Dictionary and Provenance Contract

## Core entities

- `ResearchSubject`: pseudonymous research participant or synthetic subject.
- `Specimen`: biospecimen type, source, collection time, handling and processing metadata.
- `BiologicalDomain`: domain registry identifier.
- `Measurement`: one measured/derived value with unit and provenance.
- `Biomarker`: analyte or composite indicator with context of use.
- `Mechanism`: canonical or candidate mechanism.
- `EvidenceClaim`: scoped scientific assertion linked to sources.
- `Study`: protocol, design, population, ethics and status.
- `Dataset`: source, license/permission, version, inclusion criteria and transformations.
- `ModelVersion`: code, parameters, training data, intended use and validation status.
- `ModelRun`: inputs, outputs, environment, timestamp and uncertainty.
- `AuditEvent`: actor, action, resource, timestamp and reason.

## Measurement required fields

| Field | Meaning |
|---|---|
| measurement_id | Unique immutable identifier |
| subject_id | Pseudonymous identifier; never a direct identity |
| domain_id | Biological domain |
| variable_code | Stable variable identifier |
| value | Numeric or typed value |
| unit | UCUM-compatible unit where applicable |
| observed_at | Time with timezone |
| method_id | Assay, instrument, or standardized procedure |
| specimen_id | Specimen link when applicable |
| source_dataset_id | Originating data source |
| provenance | observed / derived / estimated / simulated |
| quality_status | valid / review / rejected |
| uncertainty | Measurement/model uncertainty when available |
| model_version | Required for estimated/simulated outputs |
| transformation_id | Processing/normalization lineage |

## Provenance rules

1. Raw input is immutable; transformations create new versioned outputs.
2. An estimated or simulated result must identify its model version and inputs.
3. A derived result must identify its transformation/version.
4. All values retain original unit and any normalized unit separately.
5. Missingness has explicit reason codes; missing is not normal.
6. Clinical context and demographic covariates are collected only when justified by protocol and legal basis.
7. Use HL7 FHIR mappings where useful, but keep the internal research model explicit and versioned.

## Data status vocabulary

- `observed`: directly measured or recorded by an identified source.
- `derived`: deterministic transformation of observed/previously derived data.
- `estimated`: model-based estimate.
- `simulated`: hypothetical model output under specified assumptions.
- `not_measured`: no value collected.
- `not_applicable`: variable does not apply.
- `invalid`: failed quality or protocol checks.
