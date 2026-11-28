from medusa.security import Actor, get_current_actor


def _protocol_payload(**overrides):
    payload = {
        "protocol_id": "VAL-PROTOCOL-001",
        "title": "Synthetic regression model validation",
        "objective": "Evaluate regression error on a predeclared held-out synthetic partition.",
        "model_version_id": "MODEL-VALIDATION-001",
        "evaluation_dataset_id": "DATASET-SYN-001",
        "task_type": "regression",
        "validation_type": "internal",
        "split_strategy": "grouped_holdout",
        "evaluation_partition": "test",
        "outcome_name": "target_value",
        "min_sample_size": 6,
        "min_cluster_count": 3,
        "min_subgroup_size": 2,
        "bootstrap_replicates": 100,
        "random_seed": 42,
        "forbidden_predictors": ["post_outcome_marker"],
        "preprocessing_requirements": ["scaler"],
    }
    payload.update(overrides)
    return payload


def _evaluate_payload(**overrides):
    payload = {
        "validation_run_id": "VAL-RUN-001",
        "y_true": [1, 2, 3, 4, 5, 6, 7, 8],
        "y_pred": [1.1, 2.1, 2.8, 4.2, 4.9, 6.1, 7.2, 7.9],
        "sample_ids": [f"SAMPLE-{i}" for i in range(8)],
        "group_ids": [f"TEST-{i}" for i in range(8)],
        "feature_names": ["chronological_age", "baseline_measure"],
        "preprocessing_fit_partition": "training",
        "preprocessing_digest": "b" * 64,
        "partition_manifest": {
            "training": ["TRAIN-1", "TRAIN-2"],
            "validation": ["VALID-1", "VALID-2"],
            "test": [f"TEST-{i}" for i in range(8)],
        },
        "execution_environment": {"python": "3.12", "numpy": "2.x", "platform": "test"},
    }
    payload.update(overrides)
    return payload


def test_create_protocol_and_evaluate_regression(validation_setup):
    response = validation_setup.post("/validation-protocols", json=_protocol_payload())
    assert response.status_code == 201, response.text
    protocol = response.json()
    assert protocol["protocol_digest"]
    assert protocol["min_cluster_count"] == 3

    run = validation_setup.post(
        "/validation-protocols/VAL-PROTOCOL-001/evaluate", json=_evaluate_payload()
    )
    assert run.status_code == 201, run.text
    report = run.json()
    assert report["run_status"] == "completed"
    assert report["sample_count"] == 8
    assert report["metrics"]["mae"] > 0
    assert report["leakage_report"]["overall_status"] == "pass_with_warnings"
    assert report["report_digest"]
    assert validation_setup.get("/validation-runs/VAL-RUN-001").status_code == 200


def test_leakage_blocks_report_and_is_recorded(validation_setup):
    assert validation_setup.post("/validation-protocols", json=_protocol_payload()).status_code == 201
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-LEAK-001",
        partition_manifest={
            "training": ["TRAIN-1", "SHARED-GROUP"],
            "validation": ["VALID-1"],
            "test": ["SHARED-GROUP", "TEST-2", "TEST-3", "TEST-4", "TEST-5", "TEST-6", "TEST-7"],
        },
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-001/evaluate", json=payload)
    assert result.status_code == 201, result.text
    assert result.json()["run_status"] == "blocked"
    assert result.json()["leakage_report"]["overall_status"] == "blocked"
    assert "group ids overlap" in " ".join(result.json()["leakage_report"]["errors"]).casefold()


def test_target_leakage_and_preprocessing_fit_outside_training_are_blocked(validation_setup):
    assert validation_setup.post("/validation-protocols", json=_protocol_payload()).status_code == 201
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-FEATURE-LEAK-001",
        feature_names=["chronological_age", "target_value", "post_outcome_marker"],
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-001/evaluate", json=payload)
    assert result.status_code == 201
    assert result.json()["run_status"] == "blocked"

    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-PREPROCESS-LEAK-001",
        preprocessing_fit_partition="all_data",
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-001/evaluate", json=payload)
    assert result.status_code == 201
    assert result.json()["run_status"] == "blocked"


def test_missing_preprocessing_digest_is_blocked_when_protocol_requires_it(validation_setup):
    assert validation_setup.post("/validation-protocols", json=_protocol_payload()).status_code == 201
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-DIGEST-001",
        preprocessing_digest=None,
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-001/evaluate", json=payload)
    assert result.status_code == 201
    assert result.json()["run_status"] == "blocked"
    assert any("preprocessing_digest" in x for x in result.json()["leakage_report"]["errors"])


def test_protocol_requires_external_dataset_distinct_from_training(validation_setup):
    payload = _protocol_payload(
        protocol_id="VAL-PROTOCOL-EXT-BAD",
        validation_type="external",
        split_strategy="external_dataset",
        evaluation_partition="external",
    )
    result = validation_setup.post("/validation-protocols", json=payload)
    assert result.status_code == 422
    assert "different from the training dataset" in result.text


def test_external_validation_requires_and_accepts_new_synthetic_dataset(validation_setup):
    dataset = validation_setup.post("/datasets", json={
        "dataset_id": "DATASET-SYN-EXT-001", "name": "Independent synthetic site",
        "version": "1", "source_type": "synthetic", "access_status": "approved"
    })
    assert dataset.status_code == 201, dataset.text
    protocol = _protocol_payload(
        protocol_id="VAL-PROTOCOL-EXT-001",
        evaluation_dataset_id="DATASET-SYN-EXT-001",
        validation_type="external",
        split_strategy="external_dataset",
        evaluation_partition="external",
    )
    created = validation_setup.post("/validation-protocols", json=protocol)
    assert created.status_code == 201, created.text
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-EXT-001",
        partition_manifest={
            "training": ["TRAIN-SITE-A", "TRAIN-SITE-B"],
            "external": [f"EXT-{i}" for i in range(8)],
        },
        group_ids=[f"EXT-{i}" for i in range(8)],
    )
    run = validation_setup.post("/validation-protocols/VAL-PROTOCOL-EXT-001/evaluate", json=payload)
    assert run.status_code == 201, run.text
    assert run.json()["run_status"] == "completed"


def test_binary_classification_report_includes_calibration_and_decision_curve(validation_setup):
    protocol = _protocol_payload(
        protocol_id="VAL-PROTOCOL-CLASS-001",
        title="Synthetic binary classifier validation",
        objective="Evaluate binary probability predictions on a held-out synthetic partition.",
        task_type="binary_classification",
        outcome_name="event_occurred",
        min_positive_events=3,
        min_negative_events=3,
        decision_threshold=0.5,
        decision_thresholds=[0.1, 0.2, 0.3],
    )
    assert validation_setup.post("/validation-protocols", json=protocol).status_code == 201
    y = [0, 1, 0, 1, 0, 1, 0, 1, 0, 1]
    p = [0.1, 0.9, 0.2, 0.8, 0.15, 0.75, 0.3, 0.85, 0.05, 0.65]
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-CLASS-001",
        y_true=y,
        y_pred=p,
        group_ids=[f"TEST-CLASS-{i}" for i in range(10)],
        sample_ids=[f"SAMPLE-CLASS-{i}" for i in range(10)],
        feature_names=["baseline_marker"],
        partition_manifest={
            "training": ["TRAIN-1", "TRAIN-2"],
            "validation": ["VALID-1"],
            "test": [f"TEST-CLASS-{i}" for i in range(10)],
        },
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-CLASS-001/evaluate", json=payload)
    assert result.status_code == 201, result.text
    report = result.json()
    assert report["metrics"]["auroc"] == 1.0
    assert report["calibration"]["slope"] is not None
    assert report["decision_curve"]["status"] == "descriptive_only_not_a_clinical_recommendation"


def test_insufficient_sample_is_not_promoted_to_completed(validation_setup):
    protocol = _protocol_payload(
        protocol_id="VAL-PROTOCOL-MIN-001", min_sample_size=20, min_cluster_count=10,
        preprocessing_requirements=[],
    )
    assert validation_setup.post("/validation-protocols", json=protocol).status_code == 201
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-MIN-001",
        preprocessing_digest=None,
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-MIN-001/evaluate", json=payload)
    assert result.status_code == 201
    assert result.json()["run_status"] == "insufficient_sample"
    assert "below_min_sample_size" in result.json()["sample_size_status"]


def test_viewer_cannot_create_validation_protocol(validation_setup):
    validation_setup.app.dependency_overrides[get_current_actor] = lambda: Actor("test-viewer", "viewer")
    result = validation_setup.post("/validation-protocols", json=_protocol_payload())
    assert result.status_code == 403


def test_sample_id_overlap_between_partitions_blocks_validation(validation_setup):
    assert validation_setup.post("/validation-protocols", json=_protocol_payload()).status_code == 201
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-SAMPLE-OVERLAP-001",
        partition_sample_manifest={
            "training": ["SAMPLE-01", "TRAIN-SAMPLE-02"],
            "validation": ["VALID-SAMPLE-01"],
            "test": ["SAMPLE-01", "SAMPLE-02", "SAMPLE-03", "SAMPLE-04", "SAMPLE-05", "SAMPLE-06", "SAMPLE-07", "SAMPLE-08"],
        },
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-001/evaluate", json=payload)
    assert result.status_code == 201, result.text
    assert result.json()["run_status"] == "blocked"
    assert any("Sample IDs overlap" in item for item in result.json()["leakage_report"]["errors"])


def test_invalid_prediction_run_link_blocks_validation(validation_setup):
    assert validation_setup.post("/validation-protocols", json=_protocol_payload()).status_code == 201
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-INVALID-PREDICTION-LINK-001",
        prediction_run_id="MODEL-RUN-DOES-NOT-EXIST",
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-001/evaluate", json=payload)
    assert result.status_code == 201, result.text
    assert result.json()["run_status"] == "blocked"
    assert any("prediction_run_id" in item for item in result.json()["leakage_report"]["errors"])


def test_protocol_rejects_metric_not_appropriate_for_task(validation_setup):
    payload = _protocol_payload(primary_metric="auroc")
    result = validation_setup.post("/validation-protocols", json=payload)
    assert result.status_code == 422
    assert "primary_metric is not valid" in result.text


def test_evaluation_environment_rejects_secrets(validation_setup):
    assert validation_setup.post("/validation-protocols", json=_protocol_payload()).status_code == 201
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-SECRET-ENV-001",
        execution_environment={"python": "3.12", "api_key": "do-not-store"},
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-001/evaluate", json=payload)
    assert result.status_code == 422
    assert "Sensitive key" in result.text


def test_completed_report_does_not_return_raw_outcome_arrays(validation_setup):
    assert validation_setup.post("/validation-protocols", json=_protocol_payload()).status_code == 201
    result = validation_setup.post(
        "/validation-protocols/VAL-PROTOCOL-001/evaluate",
        json=_evaluate_payload(validation_run_id="VAL-RUN-NO-RAW-001"),
    )
    assert result.status_code == 201, result.text
    report = result.json()
    assert "y_true" not in report
    assert "y_pred" not in report
    assert report["metrics"]["protocol_selection"]["primary_metric"] == "mae"
    assert report["metrics"]["protocol_selection"]["primary_metric_value"] == report["metrics"]["mae"]


def test_sample_manifest_requires_all_predeclared_partitions_when_supplied(validation_setup):
    assert validation_setup.post("/validation-protocols", json=_protocol_payload()).status_code == 201
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-SAMPLE-MANIFEST-INCOMPLETE-001",
        partition_sample_manifest={"test": [f"SAMPLE-{i}" for i in range(8)]},
    )
    result = validation_setup.post("/validation-protocols/VAL-PROTOCOL-001/evaluate", json=payload)
    assert result.status_code == 201, result.text
    assert result.json()["run_status"] == "blocked"
    assert "omit a required partition" in " ".join(result.json()["leakage_report"]["errors"])


def test_successful_model_run_can_be_linked_to_validation_report(validation_setup):
    observed = validation_setup.post("/measurements", json={
        "measurement_id": "MEA-VALIDATION-RUN-IN",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "domain_id": "DOM-002",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "value": 1.0,
        "unit": "arbitrary_unit",
        "observed_at": "2026-01-01T10:00:00Z",
        "method_id": "METHOD-SYN-001",
        "provenance": "observed",
        "quality_status": "valid",
    })
    assert observed.status_code == 201, observed.text
    manifest = {"python": "3.12", "platform": "test", "dependencies": {"numpy": "2.x"}}
    run = validation_setup.post("/model-runs", json={
        "run_id": "RUN-VALIDATION-PREDICTIONS",
        "model_version_id": "MODEL-VALIDATION-001",
        "dataset_id": "DATASET-SYN-001",
        "environment_manifest": manifest,
        "parameters": {"demo": True},
        "input_measurement_ids": ["MEA-VALIDATION-RUN-IN"],
    })
    assert run.status_code == 201, run.text
    assert validation_setup.post("/model-runs/RUN-VALIDATION-PREDICTIONS/start", json={}).status_code == 200
    output = validation_setup.post("/measurements", json={
        "measurement_id": "MEA-VALIDATION-RUN-OUT",
        "subject_id": "SUBJ-SYN-001",
        "dataset_id": "DATASET-SYN-001",
        "domain_id": "DOM-002",
        "variable_code": "SYNTHETIC_FEATURE_01",
        "value": 1.1,
        "unit": "arbitrary_unit",
        "observed_at": "2026-01-01T10:01:00Z",
        "method_id": "METHOD-SYN-001",
        "provenance": "estimated",
        "quality_status": "valid",
        "model_version_id": "MODEL-VALIDATION-001",
        "model_run_id": "RUN-VALIDATION-PREDICTIONS",
        "parent_measurement_ids": ["MEA-VALIDATION-RUN-IN"],
    })
    assert output.status_code == 201, output.text
    completed = validation_setup.post("/model-runs/RUN-VALIDATION-PREDICTIONS/complete", json={
        "result_summary": {"synthetic": True},
        "output_measurement_ids": ["MEA-VALIDATION-RUN-OUT"],
    })
    assert completed.status_code == 200, completed.text

    assert validation_setup.post("/validation-protocols", json=_protocol_payload()).status_code == 201
    payload = _evaluate_payload(
        validation_run_id="VAL-RUN-LINKED-001",
        prediction_run_id="RUN-VALIDATION-PREDICTIONS",
    )
    report = validation_setup.post("/validation-protocols/VAL-PROTOCOL-001/evaluate", json=payload)
    assert report.status_code == 201, report.text
    assert report.json()["run_status"] == "completed"
    assert report.json()["prediction_run_id"] == "RUN-VALIDATION-PREDICTIONS"
    assert report.json()["leakage_report"]["checks"]["prediction_run_link"]["status"] == "pass"
