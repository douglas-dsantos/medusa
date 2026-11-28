# Model Run Reproducibility Contract

## ModelVersion vs ModelRun

`ModelVersion` identifies the algorithm/code release. `ModelRun` identifies one execution of that release with a specific dataset, parameter set, environment, random seed, and input measurements.

A code digest is required before a run can be created. The service records a SHA-256 digest of canonicalized parameters. The supplied environment manifest must state at least the Python version and platform; dependency versions should be provided as well.

## Run lifecycle

```text
queued -> running -> succeeded
                  -> failed
```

There is no worker/scheduler in this version. API calls record lifecycle state; they do not execute an ML model.

## Input rules

- Dataset must exist, be approved, and be synthetic in this release.
- All input measurement IDs must exist, belong to the run dataset, and have `quality_status=valid`.
- A model version marked `retired` cannot be run.
- Duplicate input IDs are rejected.

## Output rules

An `estimated` or `simulated` measurement must identify:

- `model_version_id`;
- `model_run_id` in `running` state;
- at least one parent measurement registered as an input of that run;
- unit/method/domain contract and same dataset/subject lineage checks.

The output is connected to the run through both `Measurement.model_run_id` and `ModelRunOutput`. The run completion endpoint requires the exact set of registered output measurement IDs.

If a run fails after some output records have been written, those records remain immutable and linked to the failed run. A consuming analysis must only use outputs whose `ModelRun.run_status == succeeded`. The API does not silently delete partial results.

## Captured fields

- immutable model-version identifier and code digest;
- study/dataset references;
- canonical parameters and SHA-256 digest;
- environment manifest;
- random seed;
- input and output measurement IDs;
- requested-by identity;
- queued/started/finished timestamps;
- event history and result summary/failure code.

## Still required for scientific reproducibility

A digest and manifest do not prove scientific correctness. Research protocols must separately record preprocessing, feature definitions, missing-data handling, train/validation/test split strategy, hyperparameters, library versions, hardware where material, statistical plan, exclusion rules, and evaluation metrics. Future releases should add artifact storage, deterministic environment/container digests, model package checksums, data snapshots, and automated report generation.
