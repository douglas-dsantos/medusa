# Variable Ontology Contract

Variable definitions now distinguish a MEDUSA variable code from external terminology identifiers.

| Field | Purpose |
|---|---|
| `variable_code` | Stable internal MEDUSA identifier |
| `ontology_system` | External terminology or ontology namespace, e.g. LOINC, SNOMED CT, UCUM, ChEBI, GO (only when applicable) |
| `ontology_code` | Identifier in the declared namespace |
| `biological_scale` | molecular, cellular, tissue, organ, system, organism |
| `value_type` | numeric, categorical, ordinal, boolean, text |
| `measurement_kind` | direct, proxy, composite |
| `temporal_context` | snapshot, longitudinal, interval |
| `canonical_unit` | Preferred stored/display unit for this variable |
| `allowed_units` | Exact unit strings accepted by current API |
| `unit_dimension` | Optional dimension label to support future conversion checks |
| `context_of_use` | Scientific question/population/method context where variable is intended to be used |

The current API validates exact unit membership only. It does not convert values, parse UCUM, validate LOINC/SNOMED mappings, or infer that two variables with similar names are equivalent. Ontology mappings must be checked against authoritative terminology releases before use.

A biomarker label does not automatically mean the variable is a validated biomarker of aging. Context of use, analytical validity, clinical validity, and utility are separate questions.
