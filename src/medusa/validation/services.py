from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.domain.models import (
    AuditEvent, Dataset, ModelRun, ModelVersion, ResearchStudy, ValidationProtocol,
    ValidationRun, ValidationRunEvent,
)
from medusa.domain.schemas import ValidationEvaluate, ValidationProtocolCreate
from medusa.domain.services import add_audit, new_id
from medusa.validation.engine import ValidationInputError, evaluate_predictions


def _canonical_digest(value: dict) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _hash_identifiers(values: list[str]) -> str:
    return _canonical_digest({"identifiers": sorted(set(values))})


def _normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def create_validation_protocol(
    db: Session, payload: ValidationProtocolCreate, *, actor_id: str, request_id: str | None = None
) -> ValidationProtocol:
    if db.get(ValidationProtocol, payload.protocol_id):
        raise HTTPException(409, "protocol_id already exists")
    model = db.get(ModelVersion, payload.model_version_id)
    if model is None:
        raise HTTPException(422, "Unknown model_version_id")
    if model.validation_status == "retired":
        raise HTTPException(409, "A retired model version cannot be evaluated")
    dataset = db.get(Dataset, payload.evaluation_dataset_id)
    if dataset is None or dataset.access_status != "approved":
        raise HTTPException(422, "Evaluation requires an existing approved dataset")
    if dataset.source_type != "synthetic":
        raise HTTPException(403, "This release only permits synthetic data in validation workflows")
    if not model.training_dataset_id:
        raise HTTPException(422, "ModelVersion must reference its training_dataset_id before validation")
    if payload.validation_type == "external" and model.training_dataset_id == payload.evaluation_dataset_id:
        raise HTTPException(422, "External validation requires a dataset different from the training dataset")
    if payload.validation_type == "internal" and model.training_dataset_id != payload.evaluation_dataset_id:
        raise HTTPException(422, "Internal validation must reference the model's training dataset and a separate partition manifest")
    if payload.study_id:
        study = db.get(ResearchStudy, payload.study_id)
        if study is None:
            raise HTTPException(422, "Unknown study_id")
        if study.dataset_id and study.dataset_id != payload.evaluation_dataset_id:
            raise HTTPException(422, "Protocol evaluation dataset does not match study dataset")
    if payload.validation_type == "external" and payload.split_strategy != "external_dataset":
        raise HTTPException(422, "External protocol must use external_dataset split strategy")

    digest_data = payload.model_dump(mode="json")
    digest = _canonical_digest(digest_data)
    record = ValidationProtocol(
        **payload.model_dump(), protocol_digest=digest, created_by=actor_id
    )
    db.add(record)
    add_audit(
        db, action="validation_protocol.created", resource_type="validation_protocol",
        resource_id=record.protocol_id, reason="Pre-registered validation protocol created",
        request_id=request_id, actor_id=actor_id,
        details={"task_type": record.task_type, "validation_type": record.validation_type,
                 "split_strategy": record.split_strategy, "protocol_digest": digest},
    )
    db.commit()
    db.refresh(record)
    return record


def _check_leakage(db: Session, protocol: ValidationProtocol, model: ModelVersion, payload: ValidationEvaluate) -> tuple[dict, list[str]]:
    checks: dict[str, dict] = {}
    errors: list[str] = []
    partitions = payload.partition_manifest
    required = {"training", "external"} if protocol.validation_type == "external" else {"training", "validation", "test"}
    missing = sorted(required - set(partitions))
    checks["required_partitions"] = {"status": "pass" if not missing else "fail", "missing": missing}
    if missing:
        errors.append(f"Missing required partition(s): {', '.join(missing)}")

    partition_sets = {name: set(values) for name, values in partitions.items()}
    overlapping = {}
    names = sorted(partition_sets)
    for i, name in enumerate(names):
        for other in names[i + 1:]:
            overlap = sorted(partition_sets[name] & partition_sets[other])
            if overlap:
                overlapping[f"{name}__{other}"] = {"count": len(overlap), "id_digest": _hash_identifiers(overlap)}
    checks["group_disjointness"] = {"status": "fail" if overlapping else "pass", "overlaps": overlapping}
    if overlapping:
        errors.append("Group IDs overlap across partitions; possible subject-level leakage")

    evaluation_group_set = set(payload.group_ids)
    expected_groups = partition_sets.get(protocol.evaluation_partition, set())
    missing_eval_groups = evaluation_group_set - expected_groups
    checks["evaluation_groups_match_partition"] = {
        "status": "fail" if missing_eval_groups or not expected_groups else "pass",
        "evaluation_group_count": len(evaluation_group_set),
        "partition_group_count": len(expected_groups),
        "unexpected_group_count": len(missing_eval_groups),
        "unexpected_group_digest": _hash_identifiers(list(missing_eval_groups)),
    }
    if missing_eval_groups or not expected_groups:
        errors.append("Evaluation group IDs do not match the predeclared evaluation partition")

    target = _normalize_name(protocol.outcome_name)
    features = {_normalize_name(x) for x in payload.feature_names}
    forbidden = {_normalize_name(x) for x in protocol.forbidden_predictors}
    leaked_features = sorted(features & ({target} | forbidden))
    checks["target_and_forbidden_predictor_screen"] = {
        "status": "fail" if leaked_features else ("warning" if not payload.feature_names else "pass"),
        "predictor_list_supplied": bool(payload.feature_names),
        "matched_forbidden_feature_count": len(leaked_features),
        "matched_feature_digest": _hash_identifiers(leaked_features),
    }
    if leaked_features:
        errors.append("Feature list contains the outcome or a predeclared forbidden predictor")

    preprocessing_ok = payload.preprocessing_fit_partition == "training"
    preprocessing_digest_ok = (not protocol.preprocessing_requirements) or bool(payload.preprocessing_digest)
    checks["preprocessing_fit_scope"] = {
        "status": "pass" if (preprocessing_ok and preprocessing_digest_ok) else "fail",
        "fit_partition": payload.preprocessing_fit_partition,
        "preprocessing_digest_supplied": bool(payload.preprocessing_digest),
        "requirements_declared": len(protocol.preprocessing_requirements),
    }
    if not preprocessing_ok:
        errors.append("All learned preprocessing must be fit on the training partition only")
    if not preprocessing_digest_ok:
        errors.append("Protocol-declared preprocessing requires a SHA-256 preprocessing_digest")

    sample_unique = len(set(payload.sample_ids)) == len(payload.sample_ids)
    checks["sample_id_uniqueness"] = {"status": "pass" if sample_unique else "fail"}
    if not sample_unique:
        errors.append("Duplicate sample IDs detected in evaluation input")

    sample_partition_overlap = {}
    sample_manifest = payload.partition_sample_manifest
    sample_partition_names = sorted(sample_manifest)
    for i, name in enumerate(sample_partition_names):
        for other in sample_partition_names[i + 1:]:
            overlap = sorted(set(sample_manifest[name]) & set(sample_manifest[other]))
            if overlap:
                sample_partition_overlap[f"{name}__{other}"] = {"count": len(overlap), "id_digest": _hash_identifiers(overlap)}
    eval_sample_partition = sample_manifest.get(protocol.evaluation_partition)
    unexpected_sample_ids = []
    if eval_sample_partition is not None:
        unexpected_sample_ids = sorted(set(payload.sample_ids) - set(eval_sample_partition))
    required_sample_partitions = {"training", "external"} if protocol.validation_type == "external" else {"training", "validation", "test"}
    missing_sample_partitions = sorted(required_sample_partitions - set(sample_manifest)) if sample_manifest else []
    sample_manifest_invalid = bool(sample_partition_overlap or unexpected_sample_ids or missing_sample_partitions)
    checks["sample_partition_disjointness"] = {
        "status": "fail" if sample_manifest_invalid else ("pass" if sample_manifest else "warning"),
        "overlaps": sample_partition_overlap,
        "missing_partitions": missing_sample_partitions,
        "evaluation_sample_mismatch_count": len(unexpected_sample_ids),
        "evaluation_sample_mismatch_digest": _hash_identifiers(unexpected_sample_ids),
    }
    if sample_manifest_invalid:
        errors.append("Sample IDs overlap across partitions, omit a required partition, or do not match the evaluation partition")

    dataset_separation_ok = (
        model.training_dataset_id != protocol.evaluation_dataset_id
        if protocol.validation_type == "external"
        else model.training_dataset_id == protocol.evaluation_dataset_id
    )
    checks["dataset_separation"] = {
        "status": "pass" if dataset_separation_ok else "fail",
        "validation_type": protocol.validation_type,
        "training_dataset_is_evaluation_dataset": model.training_dataset_id == protocol.evaluation_dataset_id,
    }
    if not dataset_separation_ok:
        errors.append("Training/evaluation dataset relationship contradicts the pre-registered validation type")

    prediction_run_status = "not_linked"
    if payload.prediction_run_id:
        prediction_run = db.get(ModelRun, payload.prediction_run_id)
        linked_ok = bool(
            prediction_run
            and prediction_run.run_status == "succeeded"
            and prediction_run.model_version_id == protocol.model_version_id
            and prediction_run.dataset_id == protocol.evaluation_dataset_id
        )
        prediction_run_status = "pass" if linked_ok else "fail"
        if not linked_ok:
            errors.append("prediction_run_id must reference a succeeded ModelRun for the same model version and evaluation dataset")
    checks["prediction_run_link"] = {
        "status": "warning" if prediction_run_status == "not_linked" else prediction_run_status,
        "prediction_run_id": payload.prediction_run_id,
    }

    has_warnings = any(item.get("status") == "warning" for item in checks.values())
    report = {
        "overall_status": "blocked" if errors else ("pass_with_warnings" if has_warnings else "pass"),
        "checks": checks,
        "errors": errors,
        "limitations": [
            "Automated checks detect declared split and metadata problems; they cannot prove absence of all forms of data leakage.",
            "A researcher must review feature timing, data generation, cohort construction, duplicates, and preprocessing code.",
        ],
    }
    return report, errors


def _validation_run_to_dict(record: ValidationRun) -> dict:
    return {
        "validation_run_id": record.validation_run_id,
        "protocol_id": record.protocol_id,
        "model_version_id": record.model_version_id,
        "prediction_run_id": record.prediction_run_id,
        "dataset_id": record.dataset_id,
        "evaluation_partition": record.evaluation_partition,
        "run_status": record.run_status,
        "sample_count": record.sample_count,
        "positive_events": record.positive_events,
        "negative_events": record.negative_events,
        "sample_size_status": record.sample_size_status,
        "metrics": record.metrics,
        "confidence_intervals": record.confidence_intervals,
        "calibration": record.calibration,
        "decision_curve": record.decision_curve,
        "subgroup_results": record.subgroup_results,
        "leakage_report": record.leakage_report,
        "partition_manifest_digest": record.partition_manifest_digest,
        "input_digest": record.input_digest,
        "report_digest": record.report_digest,
        "execution_environment": record.execution_environment,
        "created_by": record.created_by,
        "created_at": record.created_at.isoformat(),
    }


def evaluate_validation_run(
    db: Session, protocol_id: str, payload: ValidationEvaluate, *, actor_id: str,
    request_id: str | None = None,
) -> ValidationRun:
    if db.get(ValidationRun, payload.validation_run_id):
        raise HTTPException(409, "validation_run_id already exists")
    protocol = db.get(ValidationProtocol, protocol_id)
    if protocol is None:
        raise HTTPException(404, "Validation protocol not found")
    model = db.get(ModelVersion, protocol.model_version_id)
    dataset = db.get(Dataset, protocol.evaluation_dataset_id)
    if model is None or dataset is None:
        raise HTTPException(409, "Protocol dependencies are missing")
    if dataset.source_type != "synthetic" or dataset.access_status != "approved":
        raise HTTPException(403, "This release only validates approved synthetic datasets")
    if len(payload.y_true) * protocol.bootstrap_replicates > 10_000_000:
        raise HTTPException(413, "Bootstrap workload exceeds the synchronous API limit; use a batch validation worker")

    leakage_report, leakage_errors = _check_leakage(db, protocol, model, payload)
    valid_prediction_run_id = None
    if payload.prediction_run_id:
        linked_run = db.get(ModelRun, payload.prediction_run_id)
        if (
            linked_run
            and linked_run.run_status == "succeeded"
            and linked_run.model_version_id == protocol.model_version_id
            and linked_run.dataset_id == protocol.evaluation_dataset_id
        ):
            valid_prediction_run_id = linked_run.run_id
    partition_digest = _canonical_digest({k: _hash_identifiers(v) for k, v in sorted(payload.partition_manifest.items())})
    input_digest = _canonical_digest({
        "y_true": payload.y_true, "y_pred": payload.y_pred,
        "sample_ids_digest": _hash_identifiers(payload.sample_ids),
        "group_ids_digest": _hash_identifiers(payload.group_ids),
        "prediction_run_id": payload.prediction_run_id,
        "feature_names": sorted(payload.feature_names),
        "preprocessing_fit_partition": payload.preprocessing_fit_partition,
        "preprocessing_digest": payload.preprocessing_digest,
        "prediction_lower": payload.prediction_lower,
        "prediction_upper": payload.prediction_upper,
        "subgroup_labels": payload.subgroup_labels,
        "partition_sample_manifest_digest": _canonical_digest({k: _hash_identifiers(v) for k, v in sorted(payload.partition_sample_manifest.items())}),
    })

    metrics = {}
    confidence_intervals = {}
    calibration = {}
    decision_curve = {}
    subgroup_results = {}
    positive_events = None
    negative_events = None
    sample_size_issues: list[str] = []
    if len(payload.y_true) < protocol.min_sample_size:
        sample_size_issues.append("below_min_sample_size")
    if len(set(payload.group_ids)) < protocol.min_cluster_count:
        sample_size_issues.append("below_min_cluster_count")

    if protocol.task_type == "binary_classification":
        y_values = set(payload.y_true)
        positive_events = sum(1 for value in payload.y_true if value == 1)
        negative_events = sum(1 for value in payload.y_true if value == 0)
        if y_values.difference({0.0, 1.0}):
            leakage_errors.append("Binary classification outcomes must be coded strictly as 0/1")
            leakage_report["checks"]["binary_outcome_encoding"] = {"status": "fail"}
            leakage_report["overall_status"] = "blocked"
        else:
            leakage_report["checks"]["binary_outcome_encoding"] = {"status": "pass"}
        if positive_events < protocol.min_positive_events:
            sample_size_issues.append("below_min_positive_events")
        if negative_events < protocol.min_negative_events:
            sample_size_issues.append("below_min_negative_events")

    run_status = "blocked" if leakage_errors else "completed"
    if run_status == "completed":
        try:
            evaluation = evaluate_predictions(
                task_type=protocol.task_type,
                y_true=payload.y_true,
                y_pred=payload.y_pred,
                group_ids=payload.group_ids,
                decision_threshold=protocol.decision_threshold,
                decision_thresholds=protocol.decision_thresholds,
                bootstrap_replicates=protocol.bootstrap_replicates,
                random_seed=protocol.random_seed,
                prediction_lower=payload.prediction_lower,
                prediction_upper=payload.prediction_upper,
                subgroup_labels=payload.subgroup_labels,
                min_subgroup_size=protocol.min_subgroup_size,
                minimum_clusters_for_ci=protocol.min_cluster_count,
            )
            metrics = evaluation["metrics"]
            metrics["protocol_selection"] = {
                "primary_metric": protocol.primary_metric,
                "primary_metric_value": metrics.get(protocol.primary_metric),
                "secondary_metrics": {
                    name: metrics.get(name) for name in protocol.secondary_metrics
                },
            }
            confidence_intervals = evaluation["confidence_intervals"]
            calibration = evaluation["calibration"]
            decision_curve = evaluation["decision_curve"]
            subgroup_results = evaluation["subgroups"]
        except ValidationInputError as exc:
            raise HTTPException(422, str(exc)) from exc
        if sample_size_issues:
            run_status = "insufficient_sample"

    body = {
        "protocol_id": protocol_id,
        "protocol_digest": protocol.protocol_digest,
        "model_version_id": protocol.model_version_id,
        "prediction_run_id": payload.prediction_run_id,
        "primary_metric": protocol.primary_metric,
        "secondary_metrics": protocol.secondary_metrics,
        "dataset_id": protocol.evaluation_dataset_id,
        "evaluation_partition": protocol.evaluation_partition,
        "run_status": run_status,
        "sample_count": len(payload.y_true),
        "sample_size_status": ";".join(sample_size_issues) if sample_size_issues else "meets_preregistered_minimums",
        "metrics": metrics,
        "confidence_intervals": confidence_intervals,
        "calibration": calibration,
        "decision_curve": decision_curve,
        "subgroup_results": subgroup_results,
        "leakage_report": leakage_report,
        "partition_manifest_digest": partition_digest,
        "input_digest": input_digest,
        "execution_environment": payload.execution_environment,
        "positive_events": positive_events,
        "negative_events": negative_events,
    }
    report_digest = _canonical_digest(body)
    record = ValidationRun(
        validation_run_id=payload.validation_run_id,
        protocol_id=protocol_id,
        model_version_id=protocol.model_version_id,
        prediction_run_id=valid_prediction_run_id,
        dataset_id=protocol.evaluation_dataset_id,
        evaluation_partition=protocol.evaluation_partition,
        run_status=run_status,
        sample_count=len(payload.y_true),
        positive_events=positive_events,
        negative_events=negative_events,
        sample_size_status=body["sample_size_status"],
        metrics=metrics,
        confidence_intervals=confidence_intervals,
        calibration=calibration,
        decision_curve=decision_curve,
        subgroup_results=subgroup_results,
        leakage_report=leakage_report,
        partition_manifest_digest=partition_digest,
        input_digest=input_digest,
        report_digest=report_digest,
        execution_environment=payload.execution_environment,
        created_by=actor_id,
    )
    db.add(record)
    db.add(ValidationRunEvent(
        event_id=new_id("VRE"), validation_run_id=record.validation_run_id,
        event_type=run_status, actor_id=actor_id,
        details={"report_digest": report_digest, "error_count": len(leakage_errors)},
    ))
    add_audit(
        db, action=f"validation_run.{run_status}", resource_type="validation_run",
        resource_id=record.validation_run_id, reason="Validation report created",
        request_id=request_id, actor_id=actor_id,
        details={"protocol_id": protocol_id, "report_digest": report_digest,
                 "sample_size_status": record.sample_size_status},
    )
    db.commit()
    db.refresh(record)
    return record


def validation_run_to_dict(record: ValidationRun) -> dict:
    return _validation_run_to_dict(record)


def validation_protocol_to_dict(record: ValidationProtocol) -> dict:
    return {
        "protocol_id": record.protocol_id,
        "title": record.title,
        "objective": record.objective,
        "model_version_id": record.model_version_id,
        "study_id": record.study_id,
        "evaluation_dataset_id": record.evaluation_dataset_id,
        "task_type": record.task_type,
        "validation_type": record.validation_type,
        "split_strategy": record.split_strategy,
        "evaluation_partition": record.evaluation_partition,
        "outcome_name": record.outcome_name,
        "primary_metric": record.primary_metric,
        "secondary_metrics": record.secondary_metrics,
        "min_sample_size": record.min_sample_size,
        "min_positive_events": record.min_positive_events,
        "min_negative_events": record.min_negative_events,
        "min_subgroup_size": record.min_subgroup_size,
        "min_cluster_count": record.min_cluster_count,
        "decision_threshold": record.decision_threshold,
        "decision_thresholds": record.decision_thresholds,
        "bootstrap_replicates": record.bootstrap_replicates,
        "random_seed": record.random_seed,
        "forbidden_predictors": record.forbidden_predictors,
        "preprocessing_requirements": record.preprocessing_requirements,
        "protocol_digest": record.protocol_digest,
        "created_by": record.created_by,
        "created_at": record.created_at.isoformat(),
    }
