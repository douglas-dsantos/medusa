# Validation protocol contract

A protocol is append-only and must be registered before the final evaluation report is generated.

Required declarations:
- model version and its training dataset;
- evaluation dataset and whether evaluation is internal or external;
- task type, outcome name, primary metric, secondary metrics;
- split strategy and evaluation partition;
- minimum total sample, minimum cluster count, subgroup size, and (for binary outcomes) event minima;
- decision threshold and optional decision-curve thresholds;
- bootstrap replicate count and random seed;
- predictors known to be prohibited and preprocessing requirements.

`protocol_digest` is a SHA-256 digest of the canonical protocol JSON. The report stores this digest, the evaluation input digest, and a digest of the partition manifest. Raw evaluation arrays and IDs are not stored.

## Supported protocol types

### Internal grouped holdout

- `validation_type=internal`
- `split_strategy=grouped_holdout`
- `evaluation_partition=validation` or `test`
- model training dataset ID must equal the evaluation dataset ID;
- training, validation, and test group IDs must be mutually disjoint;
- the current evaluation group IDs must belong to the declared evaluation partition.

### External dataset

- `validation_type=external`
- `split_strategy=external_dataset`
- `evaluation_partition=external`
- model training dataset ID must differ from the evaluation dataset ID;
- training and external group IDs must be mutually disjoint;
- all evaluation group IDs must appear in the external partition.

The external dataset must be relevant to the model's intended use. A different dataset ID alone does not guarantee independent institutions, populations, geography, or time periods.

## Sample-level partition manifest

`partition_sample_manifest` is optional but recommended. If supplied, it includes sample IDs per partition and MEDUSA verifies that the evaluation sample IDs are in the declared evaluation partition and that sample IDs do not overlap across partitions.

## Optional prediction run link

`prediction_run_id` may link the report to a successful `ModelRun` for the same model version and evaluation dataset. When omitted, the report records that predictions were not linked to an in-platform inference run. This does not invalidate the metrics but reduces computational traceability.
