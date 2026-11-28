from __future__ import annotations

import math
import json
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Provenance(str, Enum):
    OBSERVED = "observed"
    DERIVED = "derived"
    ESTIMATED = "estimated"
    SIMULATED = "simulated"


class QualityStatus(str, Enum):
    VALID = "valid"
    REVIEW = "review"
    REJECTED = "rejected"


class DatasetSourceType(str, Enum):
    SYNTHETIC = "synthetic"
    PUBLIC_AUTHORIZED = "public_authorized"
    RESTRICTED_PSEUDONYMIZED = "restricted_pseudonymized"


class DatasetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    dataset_id: str = Field(min_length=3, max_length=120)
    name: str = Field(min_length=2, max_length=200)
    version: str = Field(min_length=1, max_length=80)
    source_type: DatasetSourceType
    access_status: str = Field(default="approved", pattern="^(pending|approved|denied)$")
    authorization_reference: str | None = Field(default=None, max_length=300)
    license_reference: str | None = Field(default=None, max_length=300)
    protocol_code: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_access(self):
        if self.source_type == DatasetSourceType.SYNTHETIC:
            if self.access_status != "approved":
                raise ValueError("Synthetic demo datasets must use access_status='approved'")
        elif self.access_status == "approved" and not self.authorization_reference:
            raise ValueError("Approved non-synthetic datasets require authorization_reference")
        return self


class SubjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    subject_id: str = Field(
        min_length=8, max_length=120, pattern=r"^SUBJ-[A-Z0-9][A-Z0-9_-]{1,100}$"
    )
    dataset_id: str = Field(min_length=3, max_length=120)
    pseudonymization_method: str = Field(
        default="synthetic",
        pattern="^(synthetic|trusted_third_party|study_specific)$",
    )


class StudyVisitCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    visit_id: str = Field(min_length=4, max_length=120)
    subject_id: str = Field(min_length=3, max_length=120)
    dataset_id: str = Field(min_length=3, max_length=120)
    visit_code: str = Field(min_length=2, max_length=80)
    visit_label: str = Field(min_length=2, max_length=160)
    planned_at: datetime
    window_start_at: datetime | None = None
    window_end_at: datetime | None = None
    actual_at: datetime | None = None
    visit_status: str = Field(default="planned", pattern="^(planned|completed|missed|cancelled|unknown)$")
    missing_reason: str | None = Field(default=None, pattern="^(not_collected|assay_failure|participant_unavailable|withdrawal|administrative|unknown)$")
    protocol_version: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def validate_visit(self):
        for field_name in ("planned_at", "window_start_at", "window_end_at", "actual_at"):
            value = getattr(self, field_name)
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError(f"{field_name} must include timezone information")
        if (self.window_start_at is None) != (self.window_end_at is None):
            raise ValueError("window_start_at and window_end_at must be supplied together")
        if self.window_start_at and self.window_end_at and self.window_start_at > self.window_end_at:
            raise ValueError("window_start_at cannot be later than window_end_at")
        if self.window_start_at and not (self.window_start_at <= self.planned_at <= self.window_end_at):
            raise ValueError("planned_at must fall inside the declared visit window")
        if self.visit_status == "completed" and self.actual_at is None:
            raise ValueError("completed visits require actual_at")
        if self.visit_status in {"missed", "cancelled"} and not self.missing_reason:
            raise ValueError("missed/cancelled visits require missing_reason")
        return self


class StudyVisitStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    visit_status: str = Field(pattern="^(completed|missed|cancelled|unknown)$")
    actual_at: datetime | None = None
    missing_reason: str | None = Field(default=None, pattern="^(not_collected|assay_failure|participant_unavailable|withdrawal|administrative|unknown)$")

    @model_validator(mode="after")
    def validate_status_update(self):
        if self.actual_at is not None and (self.actual_at.tzinfo is None or self.actual_at.utcoffset() is None):
            raise ValueError("actual_at must include timezone information")
        if self.visit_status == "completed" and self.actual_at is None:
            raise ValueError("completed visits require actual_at")
        if self.visit_status in {"missed", "cancelled"} and not self.missing_reason:
            raise ValueError("missed/cancelled visits require missing_reason")
        return self


class MissingnessRecordCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    missingness_id: str = Field(min_length=4, max_length=120)
    visit_id: str = Field(min_length=4, max_length=120)
    variable_code: str | None = Field(default=None, max_length=120)
    missingness_type: str = Field(pattern="^(not_collected|assay_failure|participant_unavailable|withdrawal|administrative|unknown)$")


class MethodCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    method_id: str = Field(min_length=2, max_length=120)
    name: str = Field(min_length=2, max_length=200)
    method_type: str = Field(min_length=2, max_length=80)
    method_version: str | None = Field(default=None, max_length=80)
    description: str | None = None
    source_reference: str | None = Field(default=None, max_length=300)


class VariableCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    variable_code: str = Field(min_length=2, max_length=120)
    domain_id: str = Field(min_length=7, max_length=20)
    display_name: str = Field(min_length=2, max_length=200)
    canonical_unit: str = Field(min_length=1, max_length=60)
    allowed_units: list[str] = Field(min_length=1)
    min_value: float | None = None
    max_value: float | None = None
    context_of_use: str = Field(min_length=3, max_length=300)
    ontology_system: str | None = Field(default=None, max_length=120)
    ontology_code: str | None = Field(default=None, max_length=120)
    biological_scale: str = Field(default="organ", pattern="^(molecular|cellular|tissue|organ|organism|system)$")
    value_type: str = Field(default="numeric", pattern="^(numeric|categorical|ordinal|boolean|text)$")
    measurement_kind: str = Field(default="direct", pattern="^(direct|proxy|composite)$")
    temporal_context: str = Field(default="snapshot", pattern="^(snapshot|longitudinal|interval)$")
    unit_dimension: str | None = Field(default=None, max_length=80)
    is_demo_only: bool = False

    @model_validator(mode="after")
    def validate_variable(self):
        cleaned = [u.strip() for u in self.allowed_units if u.strip()]
        units = set(cleaned)
        if len(cleaned) != len(units):
            raise ValueError("allowed_units cannot contain duplicates")
        if self.canonical_unit not in units:
            raise ValueError("canonical_unit must be included in allowed_units")
        for bound_name, bound in (("min_value", self.min_value), ("max_value", self.max_value)):
            if bound is not None and not math.isfinite(bound):
                raise ValueError(f"{bound_name} must be finite")
        if self.min_value is not None and self.max_value is not None and self.min_value > self.max_value:
            raise ValueError("min_value cannot exceed max_value")
        self.allowed_units = cleaned
        return self


class ModelVersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    model_version_id: str = Field(min_length=3, max_length=160)
    model_name: str = Field(min_length=2, max_length=200)
    version: str = Field(min_length=1, max_length=80)
    purpose: str = Field(min_length=3, max_length=300)
    validation_status: str = Field(
        default="experimental", pattern="^(experimental|internal|external|retired)$"
    )
    code_digest: str | None = Field(default=None, max_length=128)
    training_dataset_id: str | None = Field(default=None, max_length=120)


class MeasurementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    measurement_id: str = Field(min_length=3, max_length=120)
    subject_id: str = Field(min_length=3, max_length=120)
    dataset_id: str = Field(min_length=3, max_length=120)
    visit_id: str | None = Field(default=None, max_length=120)
    replicate_group_id: str | None = Field(default=None, max_length=120)
    replicate_type: str | None = Field(default=None, pattern="^(technical|biological|unspecified)$")
    domain_id: str = Field(min_length=7, max_length=20)
    variable_code: str = Field(min_length=2, max_length=120)
    value: float
    unit: str = Field(min_length=1, max_length=60)
    observed_at: datetime
    method_id: str = Field(min_length=2, max_length=120)
    provenance: Provenance
    quality_status: QualityStatus = QualityStatus.REVIEW
    uncertainty: float | None = Field(default=None, ge=0)
    model_version_id: str | None = Field(default=None, max_length=160)
    model_run_id: str | None = Field(default=None, max_length=120)
    transformation_id: str | None = Field(default=None, max_length=160)
    parent_measurement_ids: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_measurement_contract(self):
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must include timezone information")
        if not math.isfinite(self.value):
            raise ValueError("value must be finite")
        if self.uncertainty is not None and not math.isfinite(self.uncertainty):
            raise ValueError("uncertainty must be finite")
        if self.replicate_group_id and not self.replicate_type:
            raise ValueError("replicate_group_id requires replicate_type")
        if self.provenance == Provenance.OBSERVED:
            if self.model_version_id or self.model_run_id or self.transformation_id or self.parent_measurement_ids:
                raise ValueError("observed values cannot declare model/run/transformation/parent lineage")
        elif self.provenance == Provenance.DERIVED:
            if not self.transformation_id:
                raise ValueError("derived values require transformation_id")
            if not self.parent_measurement_ids:
                raise ValueError("derived values require at least one parent measurement")
            if self.model_version_id or self.model_run_id:
                raise ValueError("derived values use transformation_id, not model/run version")
        elif self.provenance in {Provenance.ESTIMATED, Provenance.SIMULATED}:
            if not self.model_version_id:
                raise ValueError("estimated/simulated values require model_version_id")
            if not self.model_run_id:
                raise ValueError("estimated/simulated values require model_run_id")
            if not self.parent_measurement_ids:
                raise ValueError("estimated/simulated values require at least one input measurement")
            if self.transformation_id:
                raise ValueError("estimated/simulated values use model_version_id, not transformation_id")
        if len(set(self.parent_measurement_ids)) != len(self.parent_measurement_ids):
            raise ValueError("parent_measurement_ids cannot contain duplicates")
        return self


class StudyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    study_id: str = Field(min_length=4, max_length=120)
    title: str = Field(min_length=5, max_length=300)
    objective: str = Field(min_length=10)
    study_type: str = Field(pattern="^(in_silico|observational|interventional|preclinical|review|validation)$")
    study_status: str = Field(default="planned", pattern="^(planned|active|completed|suspended|archived)$")
    species: str = Field(default="not_specified", min_length=2, max_length=120)
    population_description: str | None = None
    protocol_version: str = Field(min_length=1, max_length=80)
    protocol_digest: str | None = Field(default=None, min_length=16, max_length=128)
    registration_reference: str | None = Field(default=None, max_length=500)
    ethics_status: str = Field(default="pending", pattern="^(not_applicable|pending|approved|documented_not_required)$")
    ethics_reference: str | None = Field(default=None, max_length=300)
    inclusion_criteria: list[str] = Field(default_factory=list, max_length=100)
    exclusion_criteria: list[str] = Field(default_factory=list, max_length=100)
    dataset_id: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_ethics_context(self):
        human_study = self.species.strip().lower() in {"human", "homo sapiens", "humans"}
        if human_study and self.study_type not in {"in_silico", "review"}:
            if self.study_status in {"active", "completed"} and self.ethics_status not in {"approved", "documented_not_required"}:
                raise ValueError("Active/completed human research requires ethics approval or documented exemption/non-applicability")
            if self.ethics_status == "approved" and not self.ethics_reference:
                raise ValueError("Approved human research requires ethics_reference")
        return self


class EvidenceSourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_id: str = Field(min_length=3, max_length=120)
    source_type: str = Field(pattern="^(article|book|guideline|dataset|report|preprint|other)$")
    title: str = Field(min_length=4, max_length=500)
    authors: str | None = None
    publication_year: int | None = Field(default=None, ge=1800, le=2200)
    publication: str | None = Field(default=None, max_length=300)
    doi: str | None = Field(default=None, max_length=200)
    pmid: str | None = Field(default=None, max_length=40)
    isbn: str | None = Field(default=None, max_length=40)
    url: str | None = Field(default=None, max_length=1000)
    publisher: str | None = Field(default=None, max_length=200)
    edition_or_version: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def require_locator(self):
        if not any((self.doi, self.pmid, self.isbn, self.url)):
            raise ValueError("At least one persistent locator (DOI, PMID, ISBN or URL) is required")
        if self.doi:
            self.doi = self.doi.removeprefix("https://doi.org/").strip()
        return self


class EvidenceClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    claim_id: str = Field(min_length=3, max_length=120)
    statement: str = Field(min_length=15)
    claim_type: str = Field(pattern="^(association|causal|methodological|safety|translational|negative_result|other)$")
    evidence_level: str = Field(default="E0", pattern="^E[0-6]$")
    claim_status: str = Field(default="draft", pattern="^(draft|curated|retired)$")
    source_id: str = Field(min_length=3, max_length=120)
    supersedes_claim_id: str | None = Field(default=None, max_length=120)
    study_id: str | None = None
    mechanism_code: str | None = None
    domain_id: str | None = None
    species: str | None = Field(default=None, max_length=120)
    tissue_or_context: str | None = Field(default=None, max_length=300)
    study_design: str | None = Field(default=None, max_length=120)
    population_description: str | None = None
    outcome: str | None = None
    limitations: list[str] = Field(default_factory=list, max_length=100)
    reviewer_notes: str | None = None


class ModelRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    run_id: str = Field(min_length=4, max_length=120)
    model_version_id: str = Field(min_length=3, max_length=160)
    study_id: str | None = None
    dataset_id: str = Field(min_length=3, max_length=120)
    parameters: dict = Field(default_factory=dict)
    environment_manifest: dict = Field(default_factory=dict)
    random_seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    input_measurement_ids: list[str] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_parameters(self):
        if len(set(self.input_measurement_ids)) != len(self.input_measurement_ids):
            raise ValueError("input_measurement_ids cannot contain duplicates")
        if not self.environment_manifest.get("python") or not self.environment_manifest.get("platform"):
            raise ValueError("environment_manifest must include python and platform")
        dependencies = self.environment_manifest.get("dependencies")
        if not isinstance(dependencies, dict) or not dependencies:
            raise ValueError("environment_manifest.dependencies must be a non-empty object")
        try:
            serialized_parameters = json.dumps(self.parameters, sort_keys=True, allow_nan=False)
            serialized_environment = json.dumps(self.environment_manifest, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("parameters and environment_manifest must be JSON-compatible and finite") from exc
        if len(serialized_parameters.encode("utf-8")) > 65536 or len(serialized_environment.encode("utf-8")) > 65536:
            raise ValueError("parameters/environment_manifest exceed the 64 KiB contract limit")

        forbidden_keys = {"password", "token", "secret", "api_key", "apikey", "credential", "authorization"}
        def inspect_keys(value):
            if isinstance(value, dict):
                for key, nested in value.items():
                    if str(key).lower() in forbidden_keys:
                        raise ValueError(f"Sensitive key '{key}' is not allowed in model run metadata")
                    inspect_keys(nested)
            elif isinstance(value, list):
                for nested in value:
                    inspect_keys(nested)
        inspect_keys(self.parameters)
        inspect_keys(self.environment_manifest)
        return self


class ModelRunStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    worker_reference: str | None = Field(default=None, max_length=160)


class ModelRunComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_summary: dict = Field(default_factory=dict)
    output_measurement_ids: list[str] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def validate_summary(self):
        try:
            serialized = json.dumps(self.result_summary, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("result_summary must be JSON-compatible and finite") from exc
        if len(serialized.encode("utf-8")) > 65536:
            raise ValueError("result_summary exceeds the 64 KiB contract limit")
        forbidden = {"password", "token", "secret", "api_key", "apikey", "credential", "authorization"}
        def inspect_keys(value):
            if isinstance(value, dict):
                for key, nested in value.items():
                    if str(key).lower() in forbidden:
                        raise ValueError(f"Sensitive key '{key}' is not allowed in result_summary")
                    inspect_keys(nested)
            elif isinstance(value, list):
                for nested in value:
                    inspect_keys(nested)
        inspect_keys(self.result_summary)
        return self


class ModelRunFail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    failure_code: str = Field(min_length=2, max_length=100)
    safe_message: str | None = Field(default=None, max_length=300)


class ValidationProtocolCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    protocol_id: str = Field(min_length=4, max_length=120)
    title: str = Field(min_length=5, max_length=300)
    objective: str = Field(min_length=10, max_length=5000)
    model_version_id: str = Field(min_length=3, max_length=160)
    study_id: str | None = Field(default=None, max_length=120)
    evaluation_dataset_id: str = Field(min_length=3, max_length=120)
    task_type: str = Field(pattern="^(regression|binary_classification)$")
    validation_type: str = Field(pattern="^(internal|external)$")
    split_strategy: str = Field(pattern="^(grouped_holdout|external_dataset)$")
    evaluation_partition: str = Field(pattern="^(validation|test|external)$")
    outcome_name: str = Field(min_length=2, max_length=160)
    primary_metric: str | None = Field(default=None, max_length=80)
    secondary_metrics: list[str] = Field(default_factory=list, max_length=20)
    min_sample_size: int = Field(default=30, ge=2, le=1_000_000)
    min_positive_events: int = Field(default=0, ge=0, le=1_000_000)
    min_negative_events: int = Field(default=0, ge=0, le=1_000_000)
    min_subgroup_size: int = Field(default=10, ge=2, le=100_000)
    min_cluster_count: int = Field(default=10, ge=2, le=100_000)
    decision_threshold: float = Field(default=0.5, gt=0, lt=1)
    decision_thresholds: list[float] = Field(default_factory=list, max_length=30)
    bootstrap_replicates: int = Field(default=500, ge=0, le=5000)
    random_seed: int = Field(default=42, ge=0, le=2**31 - 1)
    forbidden_predictors: list[str] = Field(default_factory=list, max_length=200)
    preprocessing_requirements: list[str] = Field(default_factory=list, max_length=100)
    notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_protocol(self):
        allowed_metrics = {
            "regression": {"mae", "rmse", "r2"},
            "binary_classification": {
                "auroc", "auprc_average_precision", "brier_score",
                "sensitivity_at_prespecified_threshold", "specificity_at_prespecified_threshold",
            },
        }
        if self.primary_metric is None:
            self.primary_metric = "mae" if self.task_type == "regression" else "auroc"
        if self.primary_metric not in allowed_metrics[self.task_type]:
            raise ValueError(f"primary_metric is not valid for {self.task_type}")
        if any(metric not in allowed_metrics[self.task_type] for metric in self.secondary_metrics):
            raise ValueError(f"secondary_metrics contains a metric not valid for {self.task_type}")
        if self.primary_metric in self.secondary_metrics or len(set(self.secondary_metrics)) != len(self.secondary_metrics):
            raise ValueError("primary_metric and secondary_metrics must be unique")
        if self.validation_type == "external":
            if self.split_strategy != "external_dataset" or self.evaluation_partition != "external":
                raise ValueError("External validation requires split_strategy='external_dataset' and evaluation_partition='external'")
        else:
            if self.split_strategy == "external_dataset" or self.evaluation_partition == "external":
                raise ValueError("Internal validation must use an internal split strategy and validation/test partition")
        if self.task_type != "binary_classification" and (self.decision_thresholds or self.min_positive_events or self.min_negative_events):
            raise ValueError("Event minimums and decision thresholds apply only to binary classification")
        if self.task_type == "binary_classification":
            if any((not math.isfinite(x) or x <= 0 or x >= 1) for x in self.decision_thresholds):
                raise ValueError("decision_thresholds must be finite probabilities between 0 and 1")
        if len(set(x.casefold() for x in self.forbidden_predictors)) != len(self.forbidden_predictors):
            raise ValueError("forbidden_predictors cannot contain duplicates")
        return self


class ValidationEvaluate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    validation_run_id: str = Field(min_length=4, max_length=120)
    prediction_run_id: str | None = Field(default=None, max_length=120)
    y_true: list[float] = Field(min_length=2, max_length=100_000)
    y_pred: list[float] = Field(min_length=2, max_length=100_000)
    sample_ids: list[str] = Field(min_length=2, max_length=100_000)
    group_ids: list[str] = Field(min_length=2, max_length=100_000)
    feature_names: list[str] = Field(min_length=1, max_length=1000)
    preprocessing_fit_partition: str = Field(pattern="^(training|validation|test|all_data|unknown)$")
    preprocessing_digest: str | None = Field(default=None, pattern="^[a-fA-F0-9]{64}$")
    partition_manifest: dict[str, list[str]]
    prediction_lower: list[float] | None = Field(default=None, max_length=100_000)
    prediction_upper: list[float] | None = Field(default=None, max_length=100_000)
    subgroup_labels: dict[str, list[str]] = Field(default_factory=dict)
    execution_environment: dict = Field(default_factory=dict)
    partition_sample_manifest: dict[str, list[str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_evaluation_data(self):
        n = len(self.y_true)
        if len(self.y_pred) != n or len(self.sample_ids) != n or len(self.group_ids) != n:
            raise ValueError("y_true, y_pred, sample_ids, and group_ids must have equal lengths")
        if len(set(self.sample_ids)) != n:
            raise ValueError("sample_ids must be unique within an evaluation run")
        if any(not x.strip() for x in self.group_ids):
            raise ValueError("group_ids cannot contain blank values")
        if any(not math.isfinite(x) for x in self.y_true + self.y_pred):
            raise ValueError("y_true and y_pred must contain only finite numbers")
        if (self.prediction_lower is None) != (self.prediction_upper is None):
            raise ValueError("prediction_lower and prediction_upper must be supplied together")
        if self.prediction_lower is not None:
            if len(self.prediction_lower) != n or len(self.prediction_upper or []) != n:
                raise ValueError("prediction interval arrays must match y_true length")
            if any(not math.isfinite(x) for x in self.prediction_lower + (self.prediction_upper or [])):
                raise ValueError("prediction intervals must contain only finite numbers")
            if any(lo > hi for lo, hi in zip(self.prediction_lower, self.prediction_upper or [])):
                raise ValueError("each prediction_lower must be <= prediction_upper")
        if not self.partition_manifest:
            raise ValueError("partition_manifest is required for leakage checks")
        allowed_partitions = {"training", "validation", "test", "external"}
        if set(self.partition_manifest) - allowed_partitions:
            raise ValueError("partition_manifest contains an unknown partition")
        cleaned = {}
        for partition, values in self.partition_manifest.items():
            if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
                raise ValueError(f"partition_manifest.{partition} must be a list of nonblank group IDs")
            if len(values) != len(set(values)):
                raise ValueError(f"partition_manifest.{partition} contains duplicate group IDs")
            cleaned[partition] = values
        self.partition_manifest = cleaned
        for name, labels in self.subgroup_labels.items():
            if len(labels) != n or any(not isinstance(v, str) or not v.strip() for v in labels):
                raise ValueError(f"subgroup_labels.{name} must contain one nonblank label per sample")
        sample_manifest_allowed = {"training", "validation", "test", "external"}
        if set(self.partition_sample_manifest) - sample_manifest_allowed:
            raise ValueError("partition_sample_manifest contains an unknown partition")
        for partition, values in self.partition_sample_manifest.items():
            if any(not isinstance(v, str) or not v.strip() for v in values) or len(values) != len(set(values)):
                raise ValueError(f"partition_sample_manifest.{partition} must contain unique nonblank sample IDs")
        try:
            environment_json = json.dumps(self.execution_environment, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("execution_environment must be finite JSON-compatible data") from exc
        if len(environment_json.encode("utf-8")) > 32_768:
            raise ValueError("execution_environment exceeds 32 KiB")
        forbidden_keys = {"password", "token", "secret", "api_key", "apikey", "credential", "authorization"}
        def inspect_environment(value):
            if isinstance(value, dict):
                for key, nested in value.items():
                    if str(key).casefold() in forbidden_keys:
                        raise ValueError(f"Sensitive key '{key}' is not allowed in execution_environment")
                    inspect_environment(nested)
            elif isinstance(value, list):
                for nested in value:
                    inspect_environment(nested)
        inspect_environment(self.execution_environment)
        return self


class IntelligenceRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    run_id: str = Field(min_length=3, max_length=120)
    engine_name: str = Field(pattern="^(age|molecular|cell|tissue|organ|network|causal|longitudinal)$")
    dataset_id: str = Field(min_length=3, max_length=120)
    measurement_ids: list[str] = Field(min_length=1, max_length=5000)
    parameters: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_intelligence_payload(self):
        if len(self.measurement_ids) != len(set(self.measurement_ids)):
            raise ValueError("measurement_ids cannot contain duplicates")
        try:
            encoded = json.dumps(self.parameters, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("parameters must be finite JSON-compatible data") from exc
        if len(encoded.encode("utf-8")) > 65_536:
            raise ValueError("parameters exceeds 64 KiB")
        forbidden = {"password", "token", "secret", "api_key", "apikey", "credential", "authorization"}
        def inspect(value):
            if isinstance(value, dict):
                for key, nested in value.items():
                    if str(key).casefold() in forbidden:
                        raise ValueError(f"Sensitive key '{key}' is not allowed in parameters")
                    inspect(nested)
            elif isinstance(value, list):
                for nested in value:
                    inspect(nested)
        inspect(self.parameters)
        return self


class BiologicalNetworkNodeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    node_id: str = Field(min_length=3, max_length=120)
    label: str = Field(min_length=1, max_length=200)
    node_type: str = Field(pattern="^(gene|protein|metabolite|cell_type|process|organ|system|phenotype)$")
    organism_code: str = Field(default="unknown", min_length=1, max_length=40)
    taxon_id: str | None = Field(default=None, max_length=30)
    identifiers: list[dict[str, str]] = Field(default_factory=list, max_length=20)
    domain_codes: list[str] = Field(default_factory=list, max_length=20)
    description: str = Field(default="", max_length=3000)
    synthetic: bool = False


class BiologicalNetworkEdgeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    edge_id: str = Field(min_length=3, max_length=120)
    source_node_id: str = Field(min_length=3, max_length=120)
    target_node_id: str = Field(min_length=3, max_length=120)
    relation_type: str = Field(pattern="^(physical_interaction|catalysis|regulation|association|coexpression|transport|process_membership|organ_cross_talk)$")
    directed: bool = True
    effect_polarity: str = Field(default="unknown", pattern="^(positive|negative|unknown|not_applicable)$")
    evidence_class: str = Field(pattern="^(experimental|curated_database|computational|literature|hypothesis)$")
    causal_status: str = Field(default="unknown", pattern="^(observed_interaction|association_only|causal_hypothesis|causal_supported|unknown)$")
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_type: str = Field(pattern="^(doi|pmid|url|database_id|internal_reference)$")
    source_reference: str = Field(min_length=3, max_length=500)
    evidence_note: str = Field(default="", max_length=3000)
    context: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def prevent_causal_overclaim(self):
        if self.relation_type in {"association", "coexpression"} and self.causal_status in {"causal_hypothesis", "causal_supported"}:
            raise ValueError("Association/coexpression cannot be registered as causal; use association_only or unknown")
        if self.evidence_class == "hypothesis" and self.causal_status == "causal_supported":
            raise ValueError("A hypothesis cannot be labelled causal_supported")
        if self.source_type == "doi" and not self.source_reference.lower().startswith("10."):
            raise ValueError("DOI reference must begin with 10.")
        if self.source_type == "pmid" and not self.source_reference.isdigit():
            raise ValueError("PMID reference must contain digits only")
        if self.source_type == "url" and not self.source_reference.startswith(("https://", "http://")):
            raise ValueError("URL evidence must use http:// or https://")
        return self


class BiologicalNetworkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    network_id: str = Field(min_length=3, max_length=120)
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=3000)
    node_ids: list[str] = Field(min_length=1, max_length=2000)
    edge_ids: list[str] = Field(default_factory=list, max_length=5000)
    change_summary: str = Field(min_length=3, max_length=2000)

    @model_validator(mode="after")
    def unique_members(self):
        if len(set(self.node_ids)) != len(self.node_ids) or len(set(self.edge_ids)) != len(self.edge_ids):
            raise ValueError("node_ids and edge_ids must not contain duplicates")
        return self


class BiologicalNetworkVersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    node_ids: list[str] = Field(min_length=1, max_length=2000)
    edge_ids: list[str] = Field(default_factory=list, max_length=5000)
    change_summary: str = Field(min_length=3, max_length=2000)

    @model_validator(mode="after")
    def unique_members(self):
        if len(set(self.node_ids)) != len(self.node_ids) or len(set(self.edge_ids)) != len(self.edge_ids):
            raise ValueError("node_ids and edge_ids must not contain duplicates")
        return self


class BiologicalNetworkEvidenceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    evidence_id: str = Field(min_length=3, max_length=120)
    source_type: str = Field(pattern="^(doi|pmid|url|database_id|internal_reference)$")
    source_reference: str = Field(min_length=3, max_length=1000)
    evidence_class: str = Field(pattern="^(experimental|curated_database|computational|literature|hypothesis)$")
    evidence_direction: str = Field(default="unclear", pattern="^(supports|contradicts|unclear)$")
    evidence_level: str = Field(default="E0", pattern="^E[0-6]$")
    study_design: str = Field(default="unknown", pattern="^(interventional_experimental|observational|in_vitro|in_silico|systematic_review|database_curated|case_report|unknown)$")
    claim_scope: str = Field(default="unknown", pattern="^(direct_observation|statistical_association|mechanistic_hypothesis|causal_evidence|unknown)$")
    causal_inference_basis: str | None = Field(default=None, min_length=20, max_length=3000)
    domain_codes: list[str] = Field(default_factory=list, max_length=16)
    mechanism_codes: list[str] = Field(default_factory=list, max_length=12)
    study_context: dict = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list, max_length=30)
    source_release: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_reference(self):
        if self.source_type == "doi" and not self.source_reference.lower().startswith("10."):
            raise ValueError("DOI reference must begin with 10.")
        if self.source_type == "pmid" and not self.source_reference.isdigit():
            raise ValueError("PMID reference must contain digits only")
        if self.source_type == "url" and not self.source_reference.startswith("https://"):
            raise ValueError("Evidence URLs must use HTTPS")
        if self.claim_scope == "causal_evidence":
            if self.evidence_class == "hypothesis":
                raise ValueError("Hypothesis-class evidence cannot be labelled causal_evidence")
            if self.study_design in {"observational", "in_silico", "database_curated", "case_report", "unknown"}:
                raise ValueError("causal_evidence requires an explicitly eligible experimental/review design; observational, computational, database, case-report, and unknown designs cannot be labelled causal evidence")
            if not self.causal_inference_basis:
                raise ValueError("causal_evidence requires a documented causal_inference_basis and scope/limitations")
        elif self.causal_inference_basis and self.claim_scope not in {"mechanistic_hypothesis", "unknown"}:
            raise ValueError("causal_inference_basis is only accepted for causal_evidence or a mechanistic_hypothesis")
        if len(set(self.domain_codes)) != len(self.domain_codes) or len(set(self.mechanism_codes)) != len(self.mechanism_codes):
            raise ValueError("domain_codes and mechanism_codes cannot contain duplicates")
        return self


class BiologicalNetworkEvidenceReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    review_id: str = Field(min_length=3, max_length=120)
    review_decision: str = Field(pattern="^(supports|contradicts|uncertain)$")
    quality_assessment: str = Field(default="not_assessed", pattern="^(high|moderate|low|very_low|not_assessed)$")
    review_status: str = Field(pattern="^(accepted|needs_revision|rejected)$")
    notes: str = Field(default="", max_length=4000)
    limitations: list[str] = Field(default_factory=list, max_length=30)


class BiologicalNetworkImportBatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    import_id: str = Field(min_length=3, max_length=120)
    source_catalog: str = Field(pattern="^(reactome|string_db|biogrid|kegg|gene_ontology|generic)$")
    source_release: str = Field(min_length=1, max_length=120)
    source_uri: str | None = Field(default=None, max_length=1000)
    data_format: str = Field(pattern="^(json|csv|tsv)$")
    mapping_profile: dict = Field(default_factory=dict)
    staged_records: list[dict] = Field(min_length=1, max_length=500)
    notes: str = Field(default="", max_length=3000)

    @model_validator(mode="after")
    def safe_staging_contract(self):
        import json
        forbidden = {"email", "phone", "address", "dob", "birth_date", "patient_id", "subject_id", "participant_id", "individual_id", "cpf", "ssn", "medical_record_number", "password", "token", "secret", "api_key", "apikey", "credential", "authorization"}
        def inspect_value(value):
            if isinstance(value, dict):
                for key, nested in value.items():
                    if str(key).casefold() in forbidden:
                        raise ValueError(f"Potential personal/clinical identifier field is not allowed: {key}")
                    inspect_value(nested)
            elif isinstance(value, list):
                for nested in value:
                    inspect_value(nested)
        inspect_value(self.staged_records)
        inspect_value(self.mapping_profile)
        try:
            staged_json = json.dumps({"records": self.staged_records, "mapping_profile": self.mapping_profile}, ensure_ascii=False, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("Staged records and mapping profile must be finite JSON-compatible data") from exc
        staged_size = len(staged_json.encode("utf-8"))
        if staged_size > 500_000:
            raise ValueError("Staged records and mapping profile exceed 500 KB")
        if self.source_uri is not None and not self.source_uri.startswith("https://"):
            raise ValueError("Source URI must use HTTPS")
        return self


class BiologicalNetworkImportMappingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mapping_id: str = Field(min_length=3, max_length=120)
    record_index: int = Field(ge=0, le=499)
    source_identifier: str = Field(min_length=1, max_length=300)
    canonical_entity_type: str = Field(pattern="^(node|edge|evidence)$")
    canonical_entity_id: str | None = Field(default=None, max_length=120)
    mapping_status: str = Field(pattern="^(new|matched|ambiguous|unmapped|conflict)$")
    mapping_strategy: str = Field(pattern="^(exact_identifier|cross_reference|label_candidate|manual)$")
    proposed_payload: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_mapping(self):
        import json
        if self.mapping_status == "matched" and not self.canonical_entity_id:
            raise ValueError("matched mappings require canonical_entity_id")
        if self.mapping_status == "new" and self.canonical_entity_id:
            raise ValueError("new mappings must not predeclare canonical_entity_id")
        if self.mapping_status in {"ambiguous", "unmapped", "conflict"} and self.canonical_entity_id:
            raise ValueError("ambiguous/unmapped/conflict mappings cannot select a canonical_entity_id")
        if self.mapping_status == "new" and not self.proposed_payload:
            raise ValueError("new mappings require proposed_payload")
        encoded = json.dumps(self.proposed_payload, sort_keys=True, allow_nan=False, ensure_ascii=False)
        if len(encoded.encode("utf-8")) > 65_536:
            raise ValueError("proposed_payload exceeds 64 KiB")
        forbidden = {"email", "phone", "address", "dob", "birth_date", "patient_id", "subject_id", "participant_id", "individual_id", "cpf", "ssn", "medical_record_number", "password", "token", "secret", "api_key", "apikey", "credential", "authorization"}
        def inspect(value):
            if isinstance(value, dict):
                for key, nested in value.items():
                    if str(key).casefold() in forbidden:
                        raise ValueError(f"Forbidden identifier/sensitive key: {key}")
                    inspect(nested)
            elif isinstance(value, list):
                for nested in value:
                    inspect(nested)
        inspect(self.proposed_payload)
        return self


class BiologicalNetworkImportMappingReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    review_id: str = Field(min_length=3, max_length=120)
    decision: str = Field(pattern="^(approve|reject|request_changes)$")
    rationale: str = Field(min_length=5, max_length=4000)


class CuratorWorkspaceReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    review_id: str = Field(min_length=3, max_length=120)
    decision: str = Field(pattern="^(approve|reject|request_changes)$")
    rationale: str = Field(min_length=5, max_length=4000)
    comparison_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class BatchQualityReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    report_id: str = Field(min_length=3, max_length=120)


class PromotionReadinessCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    evaluation_id: str = Field(min_length=3, max_length=120)
    mapping_ids: list[str] = Field(min_length=1, max_length=500)
    dry_run: bool = True

    @model_validator(mode="after")
    def validate_readiness_scope(self):
        if self.dry_run is not True:
            raise ValueError("Promotion readiness evaluations are dry-run only")
        if len(self.mapping_ids) != len(set(self.mapping_ids)):
            raise ValueError("mapping_ids cannot contain duplicates")
        return self


class PromotionExecutionPlanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    plan_id: str = Field(min_length=3, max_length=120)
    evaluation_id: str = Field(min_length=3, max_length=120)
    evaluation_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class PromotionExecutionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    execution_id: str = Field(min_length=3, max_length=120)
    promotion_id: str = Field(min_length=3, max_length=120)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=200)


class PromotionExecutionReconcileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reconciliation_id: str = Field(min_length=3, max_length=120)
    rationale: str = Field(min_length=5, max_length=2000)


class BiologicalNetworkImportPromotionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    promotion_id: str = Field(min_length=3, max_length=120)
    mapping_ids: list[str] = Field(min_length=1, max_length=500)
    execution_plan_id: str | None = Field(default=None, min_length=3, max_length=120)
    execution_id: str | None = Field(default=None, min_length=3, max_length=120)

    @model_validator(mode="after")
    def unique_mappings(self):
        if len(self.mapping_ids) != len(set(self.mapping_ids)):
            raise ValueError("mapping_ids cannot contain duplicates")
        if (self.execution_plan_id is None) != (self.execution_id is None):
            raise ValueError("execution_plan_id and execution_id must be supplied together")
        return self


class BiologicalNetworkImportLicenseReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    review_id: str = Field(min_length=3, max_length=120)
    decision: str = Field(pattern="^(approved_for_ingestion|blocked|needs_clarification)$")
    license_name: str = Field(min_length=2, max_length=200)
    license_reference: str = Field(min_length=3, max_length=1000)
    terms_checked: bool
    ingestion_permitted: bool
    redistribution_allowed: bool = False
    derivative_allowed: bool = False
    attribution_required: bool = False
    attribution_text: str = Field(default="", max_length=4000)
    notes: str = Field(min_length=5, max_length=4000)

    @model_validator(mode="after")
    def validate_license_review(self):
        if self.decision == "approved_for_ingestion" and (not self.terms_checked or not self.ingestion_permitted):
            raise ValueError("Approval requires terms_checked=true and ingestion_permitted=true")
        if self.license_reference.startswith(("http://", "https://")) and not self.license_reference.startswith("https://"):
            raise ValueError("License reference URLs must use HTTPS")
        if self.attribution_required and not self.attribution_text.strip():
            raise ValueError("Attribution text is required when attribution_required=true")
        return self


class BiologicalIdentifierNamespaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    prefix: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z][A-Za-z0-9._/-]*$")
    namespace_name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=3000)
    accession_pattern: str = Field(default=r"^.+$", min_length=1, max_length=500)
    allowed_node_types: list[str] = Field(default_factory=list, max_length=8)
    case_sensitive: bool = True
    taxon_scope_id: str | None = Field(default=None, max_length=30, pattern=r"^[1-9][0-9]*$")
    uri_pattern: str | None = Field(default=None, max_length=1000)
    registry_status: str = Field(default="provisional", pattern="^(provisional|active|deprecated)$")
    source_reference: str = Field(min_length=3, max_length=1000)

    @model_validator(mode="after")
    def validate_namespace_profile(self):
        import re
        allowed = {"gene", "protein", "metabolite", "cell_type", "process", "organ", "system", "phenotype"}
        if not set(self.allowed_node_types).issubset(allowed):
            raise ValueError("allowed_node_types contains an unsupported biological node type")
        if len(set(self.allowed_node_types)) != len(self.allowed_node_types):
            raise ValueError("allowed_node_types cannot contain duplicates")
        try:
            re.compile(self.accession_pattern)
        except re.error as exc:
            raise ValueError("accession_pattern must be a valid regular expression") from exc
        if self.uri_pattern is not None:
            if not self.uri_pattern.startswith("https://") or self.uri_pattern.count("{accession}") != 1:
                raise ValueError("uri_pattern must be HTTPS and contain exactly one {accession} placeholder")
        return self


class BiologicalEntityIdentifierCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    identifier_id: str = Field(min_length=3, max_length=120)
    namespace_prefix: str = Field(min_length=1, max_length=60)
    accession: str = Field(min_length=1, max_length=300)
    source_reference: str = Field(min_length=3, max_length=1000)
    source_release: str | None = Field(default=None, max_length=120)
    assertion_basis: str = Field(default="curator_reviewed", pattern="^(curator_reviewed|source_cross_reference|import_reviewed)$")


class BiologicalTaxonCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    taxon_id: str = Field(min_length=1, max_length=30, pattern=r"^[1-9][0-9]*$")
    scientific_name: str = Field(min_length=2, max_length=300)
    rank: str = Field(default="unknown", min_length=2, max_length=80)
    parent_taxon_id: str | None = Field(default=None, max_length=30, pattern=r"^[1-9][0-9]*$")
    source_release: str = Field(min_length=1, max_length=120)
    source_reference: str = Field(min_length=3, max_length=1000)


class BiologicalEntitySynonymCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    synonym_id: str = Field(min_length=3, max_length=120)
    synonym: str = Field(min_length=1, max_length=300)
    synonym_type: str = Field(pattern="^(exact|related|broad|narrow)$")
    language_code: str = Field(default="en", min_length=2, max_length=20)
    taxon_id: str | None = Field(default=None, max_length=30, pattern=r"^[1-9][0-9]*$")
    source_reference: str = Field(min_length=3, max_length=1000)


class BiologicalEntitySynonymReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    review_id: str = Field(min_length=3, max_length=120)
    decision: str = Field(pattern="^(accept|reject|request_changes)$")
    rationale: str = Field(min_length=3, max_length=3000)


class BiologicalIdentifierValidationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    validation_id: str = Field(min_length=3, max_length=120)
    identifier: str = Field(min_length=1, max_length=500)
    requested_node_type: str | None = Field(default=None, pattern="^(gene|protein|metabolite|cell_type|process|organ|system|phenotype)$")
    requested_taxon_id: str | None = Field(default=None, max_length=30, pattern=r"^[1-9][0-9]*$")


class ExternalSnapshotStagingBridgeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    bridge_id: str = Field(min_length=3, max_length=120)
    fetch_id: str = Field(min_length=3, max_length=120)
    import_id: str = Field(min_length=3, max_length=120)
    notes: str = Field(default="", max_length=2000)


class ExternalSnapshotWorkflowCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    workflow_id: str = Field(min_length=3, max_length=120)


class ExternalReferenceLookupCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source_catalog: str = Field(pattern="^(hgnc|uniprot|reactome)$")
    query_type: str = Field(pattern="^(symbol|hgnc_id|accession|stable_id)$")
    query_value: str = Field(min_length=1, max_length=200)
    force_refresh: bool = False

    @model_validator(mode="after")
    def validate_source_query_pair(self):
        allowed = {
            "hgnc": {"symbol", "hgnc_id"},
            "uniprot": {"accession"},
            "reactome": {"stable_id"},
        }
        if self.query_type not in allowed[self.source_catalog]:
            raise ValueError("query_type is not supported for the selected source_catalog")
        return self


class BiologicalDataContractCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    contract_id: str = Field(min_length=3, max_length=120)
    resource_type: str = Field(pattern="^(dataset|measurement|network_node|network_edge|evidence|external_snapshot|import_batch|import_mapping|promotion_plan)$")
    contract_version: str = Field(pattern=r"^\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?$", max_length=40)
    status: str = Field(default="draft", pattern="^(draft|active|deprecated)$")
    required_fields: list[str] = Field(default_factory=list, max_length=80)
    field_types: dict[str, str] = Field(default_factory=dict, max_length=80)
    classification_allowlist: list[str] = Field(
        default_factory=lambda: ["synthetic", "public_authorized"], max_length=3
    )
    provenance_required: bool = True
    description: str = Field(default="", max_length=2000)
    supersedes_contract_id: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_contract(self):
        supported_types = {"string", "integer", "number", "boolean", "object", "array"}
        classifications = {"synthetic", "public_authorized", "restricted_pseudonymized"}
        if len(set(self.required_fields)) != len(self.required_fields):
            raise ValueError("required_fields cannot contain duplicates")
        if not set(self.required_fields).issubset(self.field_types.keys()):
            raise ValueError("Every required field must have a field type")
        if not set(self.field_types.values()).issubset(supported_types):
            raise ValueError("field_types contains an unsupported JSON type")
        if not self.classification_allowlist or not set(self.classification_allowlist).issubset(classifications):
            raise ValueError("classification_allowlist must contain supported classifications")
        if len(set(self.classification_allowlist)) != len(self.classification_allowlist):
            raise ValueError("classification_allowlist cannot contain duplicates")
        return self


class BiologicalDataClassificationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    classification_id: str = Field(min_length=3, max_length=120)
    resource_type: str = Field(pattern="^(dataset|network_node|network_edge|evidence|external_snapshot|import_batch|import_mapping|promotion_plan)$")
    resource_id: str = Field(min_length=1, max_length=160)
    classification: str = Field(pattern="^(synthetic|public_authorized|restricted_pseudonymized)$")
    access_status: str = Field(default="pending", pattern="^(pending|approved|denied)$")
    basis: str = Field(min_length=3, max_length=80)
    rationale: str = Field(min_length=3, max_length=3000)
    license_reference: str | None = Field(default=None, max_length=1000)
    authorization_reference: str | None = Field(default=None, max_length=1000)
    governance_reference: str | None = Field(default=None, max_length=1000)
    terms_reviewed: bool = False
    supersedes_classification_id: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_classification_references(self):
        if self.access_status == "approved" and self.classification == "public_authorized":
            if not self.license_reference or not self.terms_reviewed:
                raise ValueError("Approved public_authorized records require license_reference and terms_reviewed=true")
        if self.access_status == "approved" and self.classification == "restricted_pseudonymized":
            if not self.authorization_reference or not self.governance_reference:
                raise ValueError("Approved restricted_pseudonymized records require authorization_reference and governance_reference")
        return self


class BiologicalMechanismMapSnapshotCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    scope_type: str = Field(default="combined", pattern="^(mechanism|cross_domain|combined)$")
    mechanism_codes: list[str] = Field(default_factory=list, max_length=12)
    domain_codes: list[str] = Field(default_factory=list, max_length=16)
    limit: int = Field(default=1000, ge=1, le=2000)

    @model_validator(mode="after")
    def validate_filters(self):
        if len(set(self.mechanism_codes)) != len(self.mechanism_codes):
            raise ValueError("mechanism_codes cannot contain duplicates")
        if len(set(self.domain_codes)) != len(self.domain_codes):
            raise ValueError("domain_codes cannot contain duplicates")
        if self.scope_type == "mechanism" and not self.mechanism_codes:
            raise ValueError("mechanism scope requires at least one mechanism_code")
        if self.scope_type == "cross_domain" and len(self.domain_codes) < 2:
            raise ValueError("cross_domain scope requires at least two domain_codes")
        return self


class BiologicalMechanisticHypothesisCandidateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    candidate_id: str = Field(min_length=3, max_length=120)
    edge_id: str = Field(min_length=3, max_length=120)
    mechanism_code: str = Field(min_length=3, max_length=20)
    source_domain_code: str = Field(min_length=3, max_length=20)
    target_domain_code: str = Field(min_length=3, max_length=20)
    hypothesis_statement: str = Field(min_length=20, max_length=3000)
    limitations: list[str] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def validate_domains(self):
        if self.source_domain_code == self.target_domain_code:
            raise ValueError("source_domain_code and target_domain_code must be different")
        if any(len(item.strip()) < 10 for item in self.limitations):
            raise ValueError("Each limitation must contain at least 10 characters")
        return self


class BiologicalEvidenceContextCreate(BaseModel):
    """Structured aggregate context only; no participant identifiers or individual records."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    context_id: str = Field(min_length=3, max_length=120)
    taxon_id: str | None = Field(default=None, max_length=30)
    domain_code: str | None = Field(default=None, max_length=20)
    tissue_label: str | None = Field(default=None, max_length=200)
    tissue_ontology_id: str | None = Field(default=None, max_length=120)
    cell_type_label: str | None = Field(default=None, max_length=200)
    cell_type_ontology_id: str | None = Field(default=None, max_length=120)
    life_stage: str = Field(default="unknown", pattern="^(prenatal|neonatal|juvenile|adult|middle_aged|aged|very_old|mixed|unknown)$")
    age_min: float | None = Field(default=None, ge=0, le=1000000)
    age_max: float | None = Field(default=None, ge=0, le=1000000)
    age_unit: str = Field(default="unknown", pattern="^(day|week|month|year|unknown)$")
    study_population: str = Field(default="unknown", pattern="^(in_vivo|in_vitro|ex_vivo|organoid|in_silico|mixed|unknown)$")
    temporal_design: str = Field(default="unknown", pattern="^(cross_sectional|longitudinal|repeated_cross_sectional|time_series|unknown)$")
    intervention_category: str = Field(default="unknown", pattern="^(none|pharmacological|genetic|dietary|exercise|surgical|environmental|other|unknown)$")
    intervention_label: str | None = Field(default=None, max_length=300)
    timepoint_label: str | None = Field(default=None, max_length=160)
    timepoint_order: int | None = Field(default=None, ge=0, le=10000)
    time_from_baseline: float | None = Field(default=None, ge=0)
    follow_up_duration: float | None = Field(default=None, ge=0)
    time_unit: str = Field(default="unknown", pattern="^(hour|day|week|month|year|unknown)$")
    study_period_start_year: int | None = Field(default=None, ge=1800, le=2200)
    study_period_end_year: int | None = Field(default=None, ge=1800, le=2200)
    sample_size: int | None = Field(default=None, ge=1, le=100000000)

    @model_validator(mode="after")
    def validate_context(self):
        if self.age_min is not None and self.age_max is not None and self.age_max < self.age_min:
            raise ValueError("age_max must be greater than or equal to age_min")
        if (self.age_min is not None or self.age_max is not None) and self.age_unit == "unknown":
            raise ValueError("age_unit is required when an age range is supplied")
        if (self.time_from_baseline is not None or self.follow_up_duration is not None) and self.time_unit == "unknown":
            raise ValueError("time_unit is required when temporal values are supplied")
        if self.study_period_start_year is not None and self.study_period_end_year is not None and self.study_period_end_year < self.study_period_start_year:
            raise ValueError("study_period_end_year must not precede study_period_start_year")
        if self.timepoint_label and self.timepoint_order is None:
            raise ValueError("timepoint_order is required when timepoint_label is supplied")
        return self


class BiologicalContextStratificationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    evidence_ids: list[str] = Field(default_factory=list, max_length=1000)
    taxon_ids: list[str] = Field(default_factory=list, max_length=100)
    domain_codes: list[str] = Field(default_factory=list, max_length=100)
    mechanism_codes: list[str] = Field(default_factory=list, max_length=100)
    life_stages: list[str] = Field(default_factory=list, max_length=20)
    study_designs: list[str] = Field(default_factory=list, max_length=20)
    intervention_categories: list[str] = Field(default_factory=list, max_length=20)
    tissue_query: str | None = Field(default=None, max_length=200)
    cell_type_query: str | None = Field(default=None, max_length=200)
    group_by: list[str] = Field(default_factory=lambda: ["taxon_id", "domain_code", "tissue_label", "life_stage", "age_unit", "time_unit", "temporal_design"], max_length=8)
    limit: int = Field(default=1000, ge=1, le=2000)

    @model_validator(mode="after")
    def validate_stratification(self):
        allowed_groups = {
            "taxon_id", "domain_code", "tissue_label", "cell_type_label", "life_stage",
            "age_unit", "study_population", "temporal_design", "intervention_category", "time_unit",
            "study_design", "claim_scope", "mechanism_code",
        }
        if not self.group_by or len(set(self.group_by)) != len(self.group_by):
            raise ValueError("group_by must contain unique dimensions")
        if not set(self.group_by).issubset(allowed_groups):
            raise ValueError(f"group_by supports only: {sorted(allowed_groups)}")
        if not set(self.life_stages).issubset({"prenatal", "neonatal", "juvenile", "adult", "middle_aged", "aged", "very_old", "mixed", "unknown"}):
            raise ValueError("life_stages contains unsupported values")
        if any(len(set(values)) != len(values) for values in (self.evidence_ids, self.taxon_ids, self.domain_codes, self.mechanism_codes, self.life_stages, self.study_designs, self.intervention_categories)):
            raise ValueError("filter lists cannot contain duplicates")
        return self


class BiologicalContextOntologyMappingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mapping_id: str = Field(min_length=3, max_length=120)
    mapping_kind: str = Field(pattern="^(tissue|cell_type|life_stage)$")
    source_namespace: str = Field(min_length=2, max_length=60)
    source_identifier: str = Field(min_length=1, max_length=160)
    source_label: str = Field(min_length=1, max_length=300)
    target_namespace: str = Field(min_length=2, max_length=60)
    target_identifier: str = Field(min_length=1, max_length=160)
    target_label: str = Field(min_length=1, max_length=300)
    mapping_relation: str = Field(pattern="^(exact|narrower|broader|related)$")
    taxon_id: str | None = Field(default=None, max_length=30)
    source_reference: str = Field(min_length=3, max_length=1000)

    @model_validator(mode="after")
    def validate_taxon_scope(self):
        if self.mapping_kind == "life_stage" and not self.taxon_id:
            raise ValueError("life-stage mappings must be taxon-specific")
        if self.source_namespace == self.target_namespace and self.source_identifier == self.target_identifier and self.mapping_relation != "exact":
            raise ValueError("identical identifiers in the same namespace must use exact relation")
        return self


class BiologicalContextOntologyMappingReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: str = Field(pattern="^(accepted|rejected|needs_revision)$")
    notes: str = Field(default="", max_length=4000)


class CohortMissingnessVariable(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    missing_count: int = Field(ge=0, le=100000000)
    denominator: int = Field(ge=1, le=100000000)
    reason: str = Field(default="not_reported", pattern="^(not_reported|not_collected|assay_failure|participant_unavailable|withdrawal|administrative|unknown)$")

    @model_validator(mode="after")
    def validate_count(self):
        if self.missing_count > self.denominator:
            raise ValueError("missing_count cannot exceed denominator")
        return self


class BiologicalCohortFlowCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    flow_id: str = Field(min_length=3, max_length=120)
    cohort_code: str = Field(min_length=2, max_length=120)
    temporal_design: str = Field(default="unknown", pattern="^(cross_sectional|longitudinal|repeated_cross_sectional|time_series|unknown)$")
    screened_n: int | None = Field(default=None, ge=0, le=100000000)
    eligible_n: int | None = Field(default=None, ge=0, le=100000000)
    enrolled_n: int | None = Field(default=None, ge=0, le=100000000)
    baseline_n: int | None = Field(default=None, ge=0, le=100000000)
    followed_up_n: int | None = Field(default=None, ge=0, le=100000000)
    completed_n: int | None = Field(default=None, ge=0, le=100000000)
    analyzed_n: int | None = Field(default=None, ge=0, le=100000000)
    missingness_by_variable: dict[str, CohortMissingnessVariable] = Field(default_factory=dict, max_length=100)
    missingness_mechanism: str = Field(default="not_reported", pattern="^(not_reported|unknown|MCAR_suspected|MAR_suspected|MNAR_suspected)$")
    missingness_basis: str = Field(default="", max_length=4000)
    denominator_notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def validate_flow(self):
        ordered = [self.screened_n, self.eligible_n, self.enrolled_n, self.baseline_n,
                   self.followed_up_n, self.completed_n, self.analyzed_n]
        labels = ["screened_n", "eligible_n", "enrolled_n", "baseline_n",
                  "followed_up_n", "completed_n", "analyzed_n"]
        previous = None
        previous_name = None
        for name, value in zip(labels, ordered):
            if value is None:
                continue
            if previous is not None and value > previous:
                raise ValueError(f"{name} cannot exceed preceding reported stage {previous_name}")
            previous, previous_name = value, name
        if self.missingness_mechanism.endswith("_suspected") and len(self.missingness_basis.strip()) < 20:
            raise ValueError("suspected missingness mechanism requires an explicit basis of at least 20 characters")
        return self


class BiologicalCohortComparabilityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    evidence_ids: list[str] = Field(min_length=2, max_length=20)
    include_cohort_flow: bool = True

    @model_validator(mode="after")
    def unique_evidence(self):
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must be unique")
        return self


# ---- V4.14.0: evidence harmonization and study-level quality signals ----

class BiologicalOntologyReleaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    release_id: str = Field(min_length=3, max_length=120)
    ontology_code: str = Field(min_length=2, max_length=80, pattern=r"^[A-Za-z][A-Za-z0-9_.-]+$")
    ontology_name: str = Field(min_length=2, max_length=200)
    release_version: str = Field(min_length=1, max_length=80)
    release_date: str | None = Field(default=None, max_length=30)
    source_uri: str = Field(min_length=8, max_length=1000)
    license_reference: str = Field(min_length=3, max_length=1000)
    source_content_digest: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")

    @model_validator(mode="after")
    def validate_release(self):
        from urllib.parse import urlparse
        parsed = urlparse(self.source_uri)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("source_uri must be an HTTPS URI without embedded credentials")
        if self.release_date:
            try:
                datetime.fromisoformat(self.release_date.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("release_date must be an ISO-8601 date or datetime") from exc
        return self


class BiologicalOntologyMappingReleaseUseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    release_id: str = Field(min_length=3, max_length=120)
    use_notes: str = Field(default="", max_length=2000)


class BiologicalCohortStageDetailCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    stage_record_id: str = Field(min_length=3, max_length=120)
    stage_code: str = Field(pattern="^(screened|eligible|enrolled|randomized|baseline|followed_up|treated|completed|analyzed|safety_population|per_protocol|other)$")
    stage_label: str = Field(min_length=1, max_length=160)
    stage_order: int = Field(ge=0, le=100)
    stage_count: int = Field(ge=0, le=100000000)
    denominator: int = Field(ge=1, le=100000000)
    unit_of_analysis: str = Field(pattern="^(participants|animals|samples|specimens|visits|cells|records|other)$")
    visit_code: str | None = Field(default=None, max_length=120)
    denominator_basis: str = Field(min_length=5, max_length=2000)
    source_locator: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def validate_counts(self):
        if self.stage_count > self.denominator:
            raise ValueError("stage_count cannot exceed denominator")
        if self.stage_code == "other" and self.stage_label.strip().casefold() == "other":
            raise ValueError("other stage requires a descriptive stage_label")
        return self


class BiologicalCohortVisitMissingnessCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    missingness_id: str = Field(min_length=3, max_length=120)
    visit_code: str = Field(min_length=2, max_length=120)
    visit_label: str = Field(min_length=1, max_length=160)
    visit_order: int = Field(ge=0, le=1000)
    time_from_baseline: float | None = Field(default=None, ge=0, le=100000)
    time_unit: str = Field(default="unknown", pattern="^(day|week|month|year|unknown)$")
    variable_code: str = Field(min_length=1, max_length=120)
    expected_n: int = Field(ge=1, le=100000000)
    observed_n: int = Field(ge=0, le=100000000)
    missing_n: int = Field(ge=0, le=100000000)
    not_assessed_n: int = Field(default=0, ge=0, le=100000000)
    missing_reason: str = Field(default="unknown", pattern="^(not_reported|not_collected|assay_failure|participant_unavailable|withdrawal|administrative|unknown)$")
    denominator_basis: str = Field(min_length=5, max_length=2000)
    source_locator: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def validate_denominator(self):
        if self.observed_n + self.missing_n + self.not_assessed_n != self.expected_n:
            raise ValueError("observed_n + missing_n + not_assessed_n must equal expected_n")
        return self


class StudyQualitySignal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    judgement: str = Field(pattern="^(low_concern|some_concerns|high_concern|not_reported|not_applicable|unclear)$")
    rationale: str = Field(min_length=10, max_length=2000)
    applicability_basis: str = Field(default="", max_length=1000)
    source_locator: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def validate_applicability(self):
        if self.judgement == "not_applicable" and len(self.applicability_basis.strip()) < 10:
            raise ValueError("not_applicable requires an explicit applicability_basis")
        return self


class BiologicalStudyQualityAssessmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    assessment_id: str = Field(min_length=3, max_length=120)
    framework_code: str = Field(default="MEDUSA_STUDY_QUALITY_SIGNALS", pattern="^MEDUSA_STUDY_QUALITY_SIGNALS$")
    framework_version: str = Field(default="1.0.0", min_length=1, max_length=40)
    signals: dict[str, StudyQualitySignal] = Field(min_length=3, max_length=20)
    applicability: dict[str, str] = Field(default_factory=dict, max_length=20)
    limitations: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def validate_domains(self):
        allowed = {
            "protocol_registration", "sampling_frame", "selection_process", "randomization",
            "blinding", "measurement_validity", "confounding_control", "outcome_definition",
            "missing_data_handling", "attrition_reporting", "analysis_transparency",
            "selective_reporting", "replication", "sample_size_justification",
            "model_validation", "batch_effects",
        }
        if not set(self.signals).issubset(allowed):
            raise ValueError(f"signals contains unsupported domains: {sorted(set(self.signals) - allowed)}")
        if len(set(self.limitations)) != len(self.limitations):
            raise ValueError("limitations cannot contain duplicates")
        return self


class StudyAppraisalDomainCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    domain_code: str = Field(min_length=2, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]+$")
    domain_label: str = Field(min_length=2, max_length=160)
    judgement: str = Field(pattern="^(reported|partially_reported|not_reported|low_concern|some_concerns|high_concern|unclear|not_assessed|not_applicable)$")
    rationale: str = Field(min_length=10, max_length=2000)
    applicability_basis: str = Field(default="", max_length=1000)
    source_locator: str = Field(default="", max_length=500)
    external_judgement: str | None = Field(default=None, max_length=120)
    external_item_reference: str | None = Field(default=None, max_length=160)

    @model_validator(mode="after")
    def validate_domain(self):
        if self.judgement == "not_applicable" and len(self.applicability_basis.strip()) < 10:
            raise ValueError("not_applicable requires an explicit applicability_basis")
        return self


class BiologicalStudyAppraisalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    assessment_id: str = Field(min_length=3, max_length=120)
    profile_code: str = Field(min_length=3, max_length=100)
    target_result: str = Field(min_length=3, max_length=500)
    framework_version: str | None = Field(default=None, max_length=80)
    external_tool_variant: str | None = Field(default=None, max_length=120)
    domains: list[StudyAppraisalDomainCreate] = Field(min_length=1, max_length=40)
    limitations: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def validate_domains(self):
        codes = [item.domain_code for item in self.domains]
        if len(codes) != len(set(codes)):
            raise ValueError("domain_code values must be unique")
        if len(set(self.limitations)) != len(self.limitations):
            raise ValueError("limitations cannot contain duplicates")
        return self


class BiologicalStudyAppraisalComparisonCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    comparison_id: str = Field(min_length=3, max_length=120)
    assessment_ids: list[str] = Field(min_length=2, max_length=10)

    @model_validator(mode="after")
    def validate_ids(self):
        if len(self.assessment_ids) != len(set(self.assessment_ids)):
            raise ValueError("assessment_ids must be unique")
        return self


class BiologicalStudyAppraisalSensitivityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sensitivity_id: str = Field(min_length=3, max_length=120)
    assessment_id: str = Field(min_length=3, max_length=120)
    requested_scenarios: list[str] = Field(default_factory=lambda: ["exclude_unknown", "optimistic_bound", "pessimistic_bound"], min_length=1, max_length=3)

    @model_validator(mode="after")
    def validate_scenarios(self):
        allowed = {"exclude_unknown", "optimistic_bound", "pessimistic_bound"}
        if not set(self.requested_scenarios).issubset(allowed):
            raise ValueError("Unsupported sensitivity scenario")
        if len(set(self.requested_scenarios)) != len(self.requested_scenarios):
            raise ValueError("requested_scenarios must be unique")
        return self


class BiologicalEvidenceResultCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    result_id: str = Field(min_length=3, max_length=120)
    result_role: str = Field(default="primary", pattern="^(primary|secondary|exploratory|safety|other)$")
    result_label: str = Field(min_length=5, max_length=500)
    source_locator: str = Field(min_length=2, max_length=500)
    population_description: str = Field(min_length=3, max_length=2000)
    population_taxon_id: str | None = Field(default=None, max_length=30)
    exposure_or_intervention: str = Field(min_length=2, max_length=500)
    comparator: str = Field(min_length=2, max_length=500)
    outcome_label: str = Field(min_length=2, max_length=300)
    outcome_ontology_system: str | None = Field(default=None, max_length=120)
    outcome_ontology_code: str | None = Field(default=None, max_length=160)
    timepoint_label: str = Field(default="not_reported", max_length=160)
    timepoint_value: float | None = Field(default=None, ge=0)
    timepoint_unit: str | None = Field(default=None, max_length=40)
    analysis_population: str = Field(default="unknown", pattern="^(intention_to_treat|per_protocol|as_treated|complete_case|full_analysis_set|observed_case|unknown)$")
    effect_measure: str = Field(pattern="^(mean_difference|standardized_mean_difference|median_difference|risk_ratio|odds_ratio|hazard_ratio|rate_ratio|incidence_rate|proportion|correlation|other|not_estimated)$")
    estimate: float | None = None
    standard_error: float | None = Field(default=None, ge=0)
    ci_lower: float | None = None
    ci_upper: float | None = None
    ci_level: float | None = Field(default=None, gt=0, lt=1)
    p_value: float | None = Field(default=None, ge=0, le=1)
    unit: str = Field(min_length=1, max_length=80)
    sample_size_total: int | None = Field(default=None, gt=0)
    sample_size_exposure: int | None = Field(default=None, gt=0)
    sample_size_comparator: int | None = Field(default=None, gt=0)
    events_exposure: int | None = Field(default=None, ge=0)
    events_comparator: int | None = Field(default=None, ge=0)
    contrast_direction: str = Field(default="unknown", pattern="^(intervention_vs_comparator|exposed_vs_unexposed|group_a_vs_group_b|single_group|unknown)$")
    notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def validate_result(self):
        for field_name in ("estimate", "standard_error", "ci_lower", "ci_upper", "timepoint_value"):
            value = getattr(self, field_name)
            if value is not None and not math.isfinite(value):
                raise ValueError(f"{field_name} must be finite")
        if (self.outcome_ontology_system is None) != (self.outcome_ontology_code is None):
            raise ValueError("outcome ontology system and code must be supplied together")
        if (self.timepoint_value is None) != (self.timepoint_unit is None):
            raise ValueError("timepoint_value and timepoint_unit must be supplied together")
        if (self.ci_lower is None) != (self.ci_upper is None):
            raise ValueError("ci_lower and ci_upper must be supplied together")
        if self.ci_lower is not None and self.ci_lower > self.ci_upper:
            raise ValueError("ci_lower cannot exceed ci_upper")
        if self.ci_level is not None and self.ci_lower is None:
            raise ValueError("ci_level requires confidence interval bounds")
        if self.effect_measure == "not_estimated":
            if any(value is not None for value in (self.estimate, self.standard_error, self.ci_lower, self.ci_upper, self.p_value)):
                raise ValueError("not_estimated results cannot include numeric effect estimates")
        elif self.estimate is None:
            raise ValueError("estimated effect measures require an estimate")
        ratio_measures = {"standardized_mean_difference", "risk_ratio", "odds_ratio", "hazard_ratio", "rate_ratio", "proportion", "correlation"}
        if self.effect_measure in ratio_measures and self.unit not in {"1", "dimensionless"}:
            raise ValueError("ratio, proportion and correlation effect measures require unit '1' or 'dimensionless'")
        if self.events_exposure is not None and (self.sample_size_exposure is None or self.events_exposure > self.sample_size_exposure):
            raise ValueError("events_exposure requires sample_size_exposure and cannot exceed it")
        if self.events_comparator is not None and (self.sample_size_comparator is None or self.events_comparator > self.sample_size_comparator):
            raise ValueError("events_comparator requires sample_size_comparator and cannot exceed it")
        if self.sample_size_total is not None and self.sample_size_exposure is not None and self.sample_size_comparator is not None:
            if self.sample_size_total < self.sample_size_exposure + self.sample_size_comparator:
                raise ValueError("sample_size_total cannot be smaller than the supplied group totals")
        return self


class BiologicalEvidenceResultAppraisalLinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    link_id: str = Field(min_length=3, max_length=120)
    assessment_id: str = Field(min_length=3, max_length=120)


class BiologicalEvidenceSynthesisReadinessCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    assessment_id: str = Field(min_length=3, max_length=120)
    result_ids: list[str] = Field(min_length=2, max_length=30)

    @model_validator(mode="after")
    def validate_result_ids(self):
        if len(self.result_ids) != len(set(self.result_ids)):
            raise ValueError("result_ids must be unique")
        return self


class BiologicalEvidenceSynthesisProtocolVersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    protocol_version_id: str = Field(min_length=3, max_length=120)
    protocol_id: str = Field(min_length=3, max_length=120)
    protocol_version: str = Field(pattern=r"^\d+\.\d+\.\d+$", max_length=40)
    protocol_title: str = Field(min_length=8, max_length=500)
    review_type: str = Field(pattern=r"^(systematic_review|scoping_review|rapid_review|living_review|evidence_map|other)$")
    question_framework: str = Field(pattern=r"^(PICO|PECO|PCC|SPIDER|PICo|other)$")
    question: dict[str, str] = Field(min_length=1, max_length=12)
    inclusion_criteria: list[str] = Field(min_length=1, max_length=30)
    exclusion_criteria: list[str] = Field(default_factory=list, max_length=30)
    primary_outcomes: list[str] = Field(min_length=1, max_length=20)
    secondary_outcomes: list[str] = Field(default_factory=list, max_length=30)
    eligible_study_designs: list[str] = Field(min_length=1, max_length=30)
    target_domains: list[str] = Field(default_factory=list, max_length=30)
    protocol_status: str = Field(default="draft", pattern=r"^(draft|registered|finalized_without_registration)$")
    screening_policy: str = Field(default="dual_independent_with_adjudication", pattern=r"^(single_reviewer|dual_independent|dual_independent_with_adjudication)$")
    registration_reference: str | None = Field(default=None, max_length=1000)
    registration_date: datetime | None = None
    supersedes_protocol_version_id: str | None = Field(default=None, max_length=120)
    amendment_reason: str | None = Field(default=None, min_length=10, max_length=2000)
    amendment_category: str | None = Field(default=None, pattern=r"^(scope_change|eligibility_change|outcome_change|methods_change|administrative|other)$")
    amendment_timing: str | None = Field(default=None, pattern=r"^(before_screening|after_screening_started|after_results_access|unknown)$")
    changed_fields: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def validate_protocol(self):
        allowed = {"population", "intervention_or_exposure", "exposure", "comparator", "outcome", "context", "concept", "sample", "phenomenon_of_interest", "design", "evaluation", "research_type", "question_text", "timeframe"}
        if set(self.question) - allowed:
            raise ValueError("question contains unsupported fields")
        if any(not isinstance(v, str) or len(v) > 2000 for v in self.question.values()):
            raise ValueError("question values must be non-empty strings up to 2000 characters")
        values = {k: v.strip() for k, v in self.question.items() if isinstance(v, str) and v.strip()}
        required = {
            "PICO": {"population", "intervention_or_exposure", "comparator", "outcome"},
            "PECO": {"population", "exposure", "comparator", "outcome"},
            "PCC": {"population", "concept", "context"},
            "SPIDER": {"sample", "phenomenon_of_interest", "design", "evaluation", "research_type"},
            "PICo": {"population", "phenomenon_of_interest", "context"},
            "other": {"question_text"},
        }[self.question_framework]
        missing = sorted(required - set(values))
        if missing:
            raise ValueError(f"question missing required framework fields: {missing}")
        for field_name in ("inclusion_criteria", "exclusion_criteria", "primary_outcomes", "secondary_outcomes", "eligible_study_designs", "target_domains", "changed_fields"):
            items = getattr(self, field_name)
            if len(items) != len(set(items)):
                raise ValueError(f"{field_name} must not contain duplicates")
        if self.protocol_status == "registered" and not self.registration_reference:
            raise ValueError("registered protocols require registration_reference")
        if self.registration_date and not self.registration_reference:
            raise ValueError("registration_date requires registration_reference")
        amendment_fields = (self.amendment_reason, self.amendment_category, self.amendment_timing)
        if self.supersedes_protocol_version_id:
            if any(value is None for value in amendment_fields) or not self.changed_fields:
                raise ValueError("superseding versions require reason, category, timing and changed_fields")
        elif any(value is not None for value in amendment_fields) or self.changed_fields:
            raise ValueError("amendment metadata requires supersedes_protocol_version_id")
        return self


class BiologicalEvidenceSynthesisAnalysisPlanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    plan_id: str = Field(min_length=3, max_length=120)
    synthesis_approach: str = Field(pattern=r"^(narrative|descriptive|meta_analysis_if_eligible|not_planned)$")
    planned_effect_measures: list[str] = Field(default_factory=list, max_length=10)
    statistical_model: str = Field(default="not_specified", pattern=r"^(random_effects|fixed_effects|not_specified|not_applicable)$")
    heterogeneity_methods: list[str] = Field(default_factory=list, max_length=10)
    missing_data_strategy: str = Field(pattern=r"^(report_only|contact_authors|complete_case|multiple_imputation_planned|sensitivity_analysis|other|not_specified)$")
    missing_data_assumptions: str = Field(min_length=5, max_length=3000)
    dependence_handling: str = Field(pattern=r"^(select_one_per_study|multilevel_model|robust_variance|split_shared_groups|not_specified|not_applicable)$")
    unit_harmonization: str = Field(pattern=r"^(no_conversion|documented_conversion_factors|separate_incompatible_units|not_specified)$")
    subgroup_plan: list[str] = Field(default_factory=list, max_length=30)
    sensitivity_plan: list[str] = Field(default_factory=list, max_length=30)
    small_study_effects_plan: str = Field(default="not_planned", max_length=2000)
    multiplicity_plan: str = Field(default="not_specified", max_length=2000)
    planned_software: str = Field(default="not_specified", max_length=300)
    analysis_code_digest: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64,128}$")
    plan_status: str = Field(default="finalized", pattern=r"^finalized$")

    @model_validator(mode="after")
    def validate_analysis_plan(self):
        allowed_measures = {"mean_difference", "standardized_mean_difference", "median_difference", "risk_ratio", "odds_ratio", "hazard_ratio", "rate_ratio", "incidence_rate", "proportion", "correlation", "other"}
        allowed_heterogeneity = {"q_test", "i_squared", "tau_squared", "prediction_interval", "clinical_methodological_assessment", "not_planned"}
        if set(self.planned_effect_measures) - allowed_measures:
            raise ValueError("Unsupported planned effect measure")
        if set(self.heterogeneity_methods) - allowed_heterogeneity:
            raise ValueError("Unsupported heterogeneity method")
        for field_name in ("planned_effect_measures", "heterogeneity_methods", "subgroup_plan", "sensitivity_plan"):
            items = getattr(self, field_name)
            if len(items) != len(set(items)):
                raise ValueError(f"{field_name} must not contain duplicates")
        if self.synthesis_approach == "meta_analysis_if_eligible":
            if not self.planned_effect_measures:
                raise ValueError("meta-analysis planning requires at least one planned effect measure")
            if self.statistical_model not in {"random_effects", "fixed_effects"}:
                raise ValueError("meta-analysis planning requires a prespecified statistical model")
            if not self.heterogeneity_methods or "not_planned" in self.heterogeneity_methods:
                raise ValueError("meta-analysis planning requires an explicit heterogeneity strategy")
        return self


class BiologicalEvidenceSynthesisProtocolSelectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    selection_id: str = Field(min_length=3, max_length=120)
    result_id: str = Field(min_length=3, max_length=120)
    screening_stage: str = Field(pattern=r"^(title_abstract|full_text|adjudication)$")
    screening_round: int = Field(default=1, ge=1, le=20)
    decision: str = Field(pattern=r"^(include|exclude|awaiting_full_text|unclear|duplicate_record)$")
    rationale: str = Field(min_length=8, max_length=3000)
    exclusion_reason: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_selection(self):
        if self.decision in {"exclude", "duplicate_record"} and not self.exclusion_reason:
            raise ValueError("exclude and duplicate_record decisions require exclusion_reason")
        if self.decision not in {"exclude", "duplicate_record"} and self.exclusion_reason:
            raise ValueError("exclusion_reason is only valid for exclude or duplicate_record")
        return self
