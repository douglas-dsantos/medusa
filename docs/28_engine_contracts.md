# V3.3.0 Engine Contracts

## Common API contract

`POST /intelligence-runs`

```json
{
  "run_id": "INTEL-AGE-001",
  "engine_name": "age",
  "dataset_id": "DATASET-INTEL-SYN-001",
  "measurement_ids": ["MEA-001", "MEA-002"],
  "parameters": {}
}
```

The body is JSON-only, limited to 64 KiB of parameters and 5,000 measurement references. IDs must be unique. The service accepts only approved synthetic datasets and valid observed/derived measurements from the same dataset.

## Engine parameters

| Engine | Required parameters | Notes |
|---|---|---|
| `age` | `age_variable_code`, `target_variable_codes[]` | Age variable must be `organism` scale; cross-sectional; one visit per subject; at least 10 paired subjects for exploratory Spearman output; Benjamini-Hochberg q-values across estimable targets |
| `molecular` | none | Uses all input variables with `biological_scale=molecular`; summaries are separated by unit |
| `cell` | optional `composition_variable_codes[]`, `composition_total` | Composition requires at least two variables, common unit, and explicit total of 1 or 100 |
| `tissue` | none | Uses tissue-scale variables; descriptive per-subject least-squares slope is emitted only with at least three distinct days; trends are grouped by unit |
| `organ` | `domain_id` | Reports counts/coverage across five measurement scales; no weighted aggregate |
| `network` | `variable_codes[]` with at least two variables | Cross-sectional; one visit per subject; same subject and collection date; one unit per variable; at least 10 paired subjects per association; BH adjustment across estimable pairs |
| `causal` | `dag` object | Requires unique nodes, acyclic edges, exposure/outcome nodes, and supporting documentation fields; no effect estimation |

## Output states

- `completed`: calculations or structural checks completed. This is not model or clinical validation.
- `insufficient_sample`: a required exploratory association could not be estimated under the prototype's minimum.
- `blocked`: reserved for a future critical safety/data-contract block; invalid inputs currently receive HTTP 422/403 and no report row.

## Important implementation details

- Same-day replicates in tissue trend summaries are averaged before fitting a straight line over days. This is explicitly declared in the result.
- Cross-sectional age/network engines reject multiple visit dates for a subject among selected variables. They do not silently treat repeated measurements as independent.
- Age and network engines use Spearman rank association. Age and Network outputs include SciPy Spearman asymptotic p-values and Benjamini-Hochberg q-values (Age across target variables; Network across estimable pairs). These p-values are exploratory, not confirmatory inference.
- These methods are descriptive screens, not full longitudinal, causal, or multi-level statistical models.
