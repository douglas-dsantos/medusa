from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, String,
    Text, UniqueConstraint, event,
)
from sqlalchemy.orm import Mapped, Session, mapped_column

from medusa.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class BiologicalDomainModel(Base):
    __tablename__ = "biological_domains"

    domain_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('synthetic', 'public_authorized', 'restricted_pseudonymized')",
            name="ck_dataset_source_type",
        ),
        CheckConstraint(
            "access_status IN ('pending', 'approved', 'denied')",
            name="ck_dataset_access_status",
        ),
    )

    dataset_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    access_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    authorization_reference: Mapped[str | None] = mapped_column(String(300))
    license_reference: Mapped[str | None] = mapped_column(String(300))
    protocol_code: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ResearchSubject(Base):
    __tablename__ = "research_subjects"

    subject_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False, index=True
    )
    pseudonymization_method: Mapped[str] = mapped_column(String(40), nullable=False, default="synthetic")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class StudyVisit(Base):
    """Mutable visit state; each state transition is separately captured in AuditEvent."""
    __tablename__ = "study_visits"
    __table_args__ = (
        CheckConstraint(
            "visit_status IN ('planned', 'completed', 'missed', 'cancelled', 'unknown')",
            name="ck_study_visit_status",
        ),
        UniqueConstraint("subject_id", "visit_code", name="uq_subject_visit_code"),
        CheckConstraint("(window_start_at IS NULL AND window_end_at IS NULL) OR (window_start_at IS NOT NULL AND window_end_at IS NOT NULL AND window_start_at <= window_end_at)", name="ck_study_visit_window"),
        CheckConstraint("missing_reason IS NULL OR missing_reason IN ('not_collected', 'assay_failure', 'participant_unavailable', 'withdrawal', 'administrative', 'unknown')", name="ck_study_visit_missing_reason"),
        CheckConstraint("(visit_status <> 'completed' OR actual_at IS NOT NULL) AND (visit_status NOT IN ('missed', 'cancelled') OR missing_reason IS NOT NULL)", name="ck_study_visit_state_contract"),
        Index("ix_study_visits_subject_planned", "subject_id", "planned_at"),
    )

    visit_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("research_subjects.subject_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False
    )
    visit_code: Mapped[str] = mapped_column(String(80), nullable=False)
    visit_label: Mapped[str] = mapped_column(String(160), nullable=False)
    planned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    actual_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    visit_status: Mapped[str] = mapped_column(String(20), nullable=False, default="planned")
    missing_reason: Mapped[str | None] = mapped_column(String(60))
    protocol_version: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class MissingnessRecord(Base):
    """Append-only controlled-vocabulary record for an absent visit or variable."""
    __tablename__ = "missingness_records"
    __table_args__ = (
        CheckConstraint(
            "missingness_type IN ('not_collected', 'assay_failure', 'participant_unavailable', 'withdrawal', 'administrative', 'unknown')",
            name="ck_missingness_type",
        ),
        Index("ix_missingness_visit_recorded", "visit_id", "recorded_at"),
    )

    missingness_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    visit_id: Mapped[str] = mapped_column(
        ForeignKey("study_visits.visit_id", ondelete="RESTRICT"), nullable=False
    )
    variable_code: Mapped[str | None] = mapped_column(
        ForeignKey("variable_definitions.variable_code", ondelete="RESTRICT")
    )
    missingness_type: Mapped[str] = mapped_column(String(40), nullable=False)
    recorded_by: Mapped[str] = mapped_column(String(120), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class MeasurementMethod(Base):
    __tablename__ = "measurement_methods"

    method_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    method_type: Mapped[str] = mapped_column(String(80), nullable=False)
    method_version: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    source_reference: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class VariableDefinition(Base):
    __tablename__ = "variable_definitions"
    __table_args__ = (
        UniqueConstraint("variable_code", "domain_id", name="uq_variable_domain"),
    )

    variable_code: Mapped[str] = mapped_column(String(120), primary_key=True)
    domain_id: Mapped[str] = mapped_column(
        ForeignKey("biological_domains.domain_id", ondelete="RESTRICT"), nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    canonical_unit: Mapped[str] = mapped_column(String(60), nullable=False)
    allowed_units: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    min_value: Mapped[float | None] = mapped_column(Float)
    max_value: Mapped[float | None] = mapped_column(Float)
    context_of_use: Mapped[str] = mapped_column(String(300), nullable=False)
    ontology_system: Mapped[str | None] = mapped_column(String(120))
    ontology_code: Mapped[str | None] = mapped_column(String(120))
    biological_scale: Mapped[str] = mapped_column(String(30), nullable=False, default="organ")
    value_type: Mapped[str] = mapped_column(String(30), nullable=False, default="numeric")
    measurement_kind: Mapped[str] = mapped_column(String(30), nullable=False, default="direct")
    temporal_context: Mapped[str] = mapped_column(String(30), nullable=False, default="snapshot")
    unit_dimension: Mapped[str | None] = mapped_column(String(80))
    is_demo_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        CheckConstraint(
            "validation_status IN ('experimental', 'internal', 'external', 'retired')",
            name="ck_model_validation_status",
        ),
    )

    model_version_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    model_name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    purpose: Mapped[str] = mapped_column(String(300), nullable=False)
    validation_status: Mapped[str] = mapped_column(String(30), nullable=False, default="experimental")
    code_digest: Mapped[str | None] = mapped_column(String(128))
    training_dataset_id: Mapped[str | None] = mapped_column(
        ForeignKey("datasets.dataset_id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class Measurement(Base):
    __tablename__ = "measurements"
    __table_args__ = (
        CheckConstraint(
            "provenance IN ('observed', 'derived', 'estimated', 'simulated')",
            name="ck_measurement_provenance",
        ),
        CheckConstraint(
            "quality_status IN ('valid', 'review', 'rejected')",
            name="ck_measurement_quality",
        ),
        CheckConstraint("uncertainty IS NULL OR uncertainty >= 0", name="ck_uncertainty_nonnegative"),
        CheckConstraint("replicate_type IS NULL OR replicate_type IN ('technical', 'biological', 'unspecified')", name="ck_measurement_replicate_type"),
        CheckConstraint("replicate_group_id IS NULL OR replicate_type IS NOT NULL", name="ck_measurement_replicate_group_type"),
        Index("ix_measurements_subject_time", "subject_id", "observed_at"),
        Index("ix_measurements_domain_variable", "domain_id", "variable_code"),
    )

    measurement_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("research_subjects.subject_id", ondelete="RESTRICT"), nullable=False
    )
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False
    )
    visit_id: Mapped[str | None] = mapped_column(
        ForeignKey("study_visits.visit_id", ondelete="RESTRICT"), nullable=True, index=True
    )
    replicate_group_id: Mapped[str | None] = mapped_column(String(120))
    replicate_type: Mapped[str | None] = mapped_column(String(20))
    domain_id: Mapped[str] = mapped_column(
        ForeignKey("biological_domains.domain_id", ondelete="RESTRICT"), nullable=False
    )
    variable_code: Mapped[str] = mapped_column(
        ForeignKey("variable_definitions.variable_code", ondelete="RESTRICT"), nullable=False
    )
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(60), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    method_id: Mapped[str] = mapped_column(
        ForeignKey("measurement_methods.method_id", ondelete="RESTRICT"), nullable=False
    )
    provenance: Mapped[str] = mapped_column(String(20), nullable=False)
    quality_status: Mapped[str] = mapped_column(String(20), nullable=False, default="review")
    uncertainty: Mapped[float | None] = mapped_column(Float)
    model_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_versions.model_version_id", ondelete="RESTRICT")
    )
    model_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_runs.run_id", ondelete="RESTRICT")
    )
    transformation_id: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class MeasurementLineage(Base):
    __tablename__ = "measurement_lineage"
    __table_args__ = (
        CheckConstraint(
            "child_measurement_id <> parent_measurement_id",
            name="ck_lineage_not_self_referential",
        ),
    )

    child_measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.measurement_id", ondelete="RESTRICT"), primary_key=True
    )
    parent_measurement_id: Mapped[str] = mapped_column(
        ForeignKey("measurements.measurement_id", ondelete="RESTRICT"), primary_key=True
    )
    transformation_id: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_resource_time", "resource_type", "resource_id", "created_at"),
    )

    event_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    actor_id: Mapped[str] = mapped_column(String(160), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(160), nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(160))
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


# Application-level defense for both ORM updates and deletes. PostgreSQL migration
# also installs a DB trigger; database-owner privileges can still bypass controls.
IMMUTABLE_RECORD_TYPES = (AuditEvent, Measurement, MeasurementLineage, MeasurementMethod)


@event.listens_for(Session, "before_flush")
def _deny_immutable_record_mutation(session, flush_context, instances):
    for obj in session.dirty:
        if isinstance(obj, IMMUTABLE_RECORD_TYPES) and session.is_modified(obj, include_collections=True):
            raise ValueError(f"{type(obj).__name__} is append-only and cannot be updated")
    for obj in session.deleted:
        if isinstance(obj, IMMUTABLE_RECORD_TYPES):
            raise ValueError(f"{type(obj).__name__} is append-only and cannot be deleted")


class BiologicalModuleRun(Base):
    """Append-only execution record for the reconstructed biological research modules."""
    __tablename__ = "biological_module_runs"
    __table_args__ = (
        CheckConstraint(
            "run_status IN ('completed', 'blocked')",
            name="ck_biological_module_run_status",
        ),
        CheckConstraint(
            "data_scope = 'synthetic_only'",
            name="ck_biological_module_run_data_scope",
        ),
        Index("ix_biological_module_runs_module_created", "module_code", "created_at"),
    )

    run_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    module_code: Mapped[str] = mapped_column(String(80), nullable=False)
    module_version: Mapped[str] = mapped_column(String(40), nullable=False)
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    provenance_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    run_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    run_status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")
    data_scope: Mapped[str] = mapped_column(String(30), nullable=False, default="synthetic_only")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalRunLink(Base):
    """Append-only typed links from a biological execution to Data Core/evidence records."""
    __tablename__ = "biological_run_links"
    __table_args__ = (
        CheckConstraint(
            "link_kind IN ('model_component', 'output_variable', 'input_measurement', 'evidence_context')",
            name="ck_biological_run_link_kind",
        ),
        CheckConstraint(
            "(CASE WHEN model_version_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN variable_code IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN measurement_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN claim_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_biological_run_link_one_target",
        ),
        CheckConstraint(
            "(link_kind = 'model_component' AND model_version_id IS NOT NULL) OR "
            "(link_kind = 'output_variable' AND variable_code IS NOT NULL) OR "
            "(link_kind = 'input_measurement' AND measurement_id IS NOT NULL) OR "
            "(link_kind = 'evidence_context' AND claim_id IS NOT NULL)",
            name="ck_biological_run_link_kind_target",
        ),
        Index("ix_biological_run_links_run", "run_id"),
        Index("ix_biological_run_links_claim", "claim_id"),
        Index("ix_biological_run_links_measurement", "measurement_id"),
    )

    link_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("biological_module_runs.run_id", ondelete="RESTRICT"), nullable=False
    )
    link_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    model_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("model_versions.model_version_id", ondelete="RESTRICT")
    )
    variable_code: Mapped[str | None] = mapped_column(
        ForeignKey("variable_definitions.variable_code", ondelete="RESTRICT")
    )
    measurement_id: Mapped[str | None] = mapped_column(
        ForeignKey("measurements.measurement_id", ondelete="RESTRICT")
    )
    claim_id: Mapped[str | None] = mapped_column(
        ForeignKey("evidence_claims.claim_id", ondelete="RESTRICT")
    )
    relation: Mapped[str] = mapped_column(String(60), nullable=False)
    link_context_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class UserAccount(Base):
    __tablename__ = "user_accounts"
    __table_args__ = (
        CheckConstraint("role IN ('viewer', 'researcher', 'curator', 'admin')", name="ck_user_role"),
    )

    username: Mapped[str] = mapped_column(String(120), primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(300), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MechanismModel(Base):
    __tablename__ = "mechanisms"

    mechanism_code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    taxonomy_reference: Mapped[str] = mapped_column(String(300), nullable=False)
    taxonomy_version: Mapped[str] = mapped_column(String(40), nullable=False, default="Hallmarks 2023")


class ResearchStudy(Base):
    __tablename__ = "research_studies"
    __table_args__ = (
        CheckConstraint("study_type IN ('in_silico', 'observational', 'interventional', 'preclinical', 'review', 'validation')", name="ck_study_type"),
        CheckConstraint("study_status IN ('planned', 'active', 'completed', 'suspended', 'archived')", name="ck_study_status"),
        CheckConstraint("ethics_status IN ('not_applicable', 'pending', 'approved', 'documented_not_required')", name="ck_study_ethics_status"),
    )

    study_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    study_type: Mapped[str] = mapped_column(String(30), nullable=False)
    study_status: Mapped[str] = mapped_column(String(20), nullable=False, default="planned")
    species: Mapped[str] = mapped_column(String(120), nullable=False, default="not_specified")
    population_description: Mapped[str | None] = mapped_column(Text)
    protocol_version: Mapped[str] = mapped_column(String(80), nullable=False)
    protocol_digest: Mapped[str | None] = mapped_column(String(128))
    registration_reference: Mapped[str | None] = mapped_column(String(500))
    ethics_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    ethics_reference: Mapped[str | None] = mapped_column(String(300))
    inclusion_criteria: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    exclusion_criteria: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="RESTRICT"))
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class EvidenceSource(Base):
    __tablename__ = "evidence_sources"
    __table_args__ = (
        CheckConstraint("source_type IN ('article', 'book', 'guideline', 'dataset', 'report', 'preprint', 'other')", name="ck_evidence_source_type"),
        UniqueConstraint("doi", name="uq_evidence_source_doi"),
        UniqueConstraint("pmid", name="uq_evidence_source_pmid"),
    )

    source_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    authors: Mapped[str | None] = mapped_column(Text)
    publication_year: Mapped[int | None] = mapped_column(Integer)
    publication: Mapped[str | None] = mapped_column(String(300))
    doi: Mapped[str | None] = mapped_column(String(200))
    pmid: Mapped[str | None] = mapped_column(String(40))
    isbn: Mapped[str | None] = mapped_column(String(40))
    url: Mapped[str | None] = mapped_column(String(1000))
    publisher: Mapped[str | None] = mapped_column(String(200))
    edition_or_version: Mapped[str | None] = mapped_column(String(100))
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class EvidenceClaim(Base):
    __tablename__ = "evidence_claims"
    __table_args__ = (
        CheckConstraint("claim_type IN ('association', 'causal', 'methodological', 'safety', 'translational', 'negative_result', 'other')", name="ck_evidence_claim_type"),
        CheckConstraint("evidence_level IN ('E0', 'E1', 'E2', 'E3', 'E4', 'E5', 'E6')", name="ck_evidence_level"),
        CheckConstraint("claim_status IN ('draft', 'curated', 'retired')", name="ck_claim_status"),
        Index("ix_evidence_claim_mechanism_domain", "mechanism_code", "domain_id"),
    )

    claim_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    claim_type: Mapped[str] = mapped_column(String(30), nullable=False)
    evidence_level: Mapped[str] = mapped_column(String(2), nullable=False, default="E0")
    claim_status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    source_id: Mapped[str] = mapped_column(ForeignKey("evidence_sources.source_id", ondelete="RESTRICT"), nullable=False)
    supersedes_claim_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_claims.claim_id", ondelete="RESTRICT"))
    study_id: Mapped[str | None] = mapped_column(ForeignKey("research_studies.study_id", ondelete="RESTRICT"))
    mechanism_code: Mapped[str | None] = mapped_column(ForeignKey("mechanisms.mechanism_code", ondelete="RESTRICT"))
    domain_id: Mapped[str | None] = mapped_column(ForeignKey("biological_domains.domain_id", ondelete="RESTRICT"))
    species: Mapped[str | None] = mapped_column(String(120))
    tissue_or_context: Mapped[str | None] = mapped_column(String(300))
    study_design: Mapped[str | None] = mapped_column(String(120))
    population_description: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(Text)
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    reviewer_notes: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ModelRun(Base):
    __tablename__ = "model_runs"
    __table_args__ = (
        CheckConstraint("run_status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')", name="ck_model_run_status"),
        Index("ix_model_runs_model_created", "model_version_id", "created_at"),
    )

    run_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    model_version_id: Mapped[str] = mapped_column(ForeignKey("model_versions.model_version_id", ondelete="RESTRICT"), nullable=False)
    study_id: Mapped[str | None] = mapped_column(ForeignKey("research_studies.study_id", ondelete="RESTRICT"))
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False)
    run_status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    parameters_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    environment_manifest: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    random_seed: Mapped[int | None] = mapped_column(Integer)
    code_digest: Mapped[str] = mapped_column(String(128), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(120), nullable=False)
    result_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    failure_code: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelRunInput(Base):
    __tablename__ = "model_run_inputs"

    run_id: Mapped[str] = mapped_column(ForeignKey("model_runs.run_id", ondelete="RESTRICT"), primary_key=True)
    measurement_id: Mapped[str] = mapped_column(ForeignKey("measurements.measurement_id", ondelete="RESTRICT"), primary_key=True)
    input_role: Mapped[str] = mapped_column(String(80), nullable=False, default="input")


class ModelRunOutput(Base):
    __tablename__ = "model_run_outputs"

    run_id: Mapped[str] = mapped_column(ForeignKey("model_runs.run_id", ondelete="RESTRICT"), primary_key=True)
    measurement_id: Mapped[str] = mapped_column(ForeignKey("measurements.measurement_id", ondelete="RESTRICT"), primary_key=True)
    output_role: Mapped[str] = mapped_column(String(80), nullable=False, default="primary_output")


class ModelRunEvent(Base):
    __tablename__ = "model_run_events"

    event_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("model_runs.run_id", ondelete="RESTRICT"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


# The immutable rows are append-only through ORM and DB-level controls. ModelRun itself
# is a stateful aggregate; its state transitions are separately represented by events.
IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (EvidenceSource, EvidenceClaim, ModelRunInput, ModelRunOutput, ModelRunEvent)


class ValidationProtocol(Base):
    """Pre-registered, immutable protocol for a model evaluation."""
    __tablename__ = "validation_protocols"
    __table_args__ = (
        CheckConstraint("task_type IN ('regression', 'binary_classification')", name="ck_validation_task_type"),
        CheckConstraint("validation_type IN ('internal', 'external')", name="ck_validation_type"),
        CheckConstraint("split_strategy IN ('grouped_holdout', 'external_dataset')", name="ck_validation_split_strategy"),
        CheckConstraint("evaluation_partition IN ('validation', 'test', 'external')", name="ck_validation_partition"),
        CheckConstraint("min_sample_size >= 2", name="ck_validation_min_sample_size"),
        CheckConstraint("min_positive_events >= 0 AND min_negative_events >= 0", name="ck_validation_event_minimums"),
        CheckConstraint("min_cluster_count >= 2", name="ck_validation_min_cluster_count"),
        CheckConstraint("decision_threshold > 0 AND decision_threshold < 1", name="ck_validation_threshold"),
        CheckConstraint("bootstrap_replicates >= 0 AND bootstrap_replicates <= 5000", name="ck_validation_bootstrap_replicates"),
        Index("ix_validation_protocols_model_created", "model_version_id", "created_at"),
    )

    protocol_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    model_version_id: Mapped[str] = mapped_column(ForeignKey("model_versions.model_version_id", ondelete="RESTRICT"), nullable=False)
    study_id: Mapped[str | None] = mapped_column(ForeignKey("research_studies.study_id", ondelete="RESTRICT"))
    evaluation_dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False)
    task_type: Mapped[str] = mapped_column(String(30), nullable=False)
    validation_type: Mapped[str] = mapped_column(String(20), nullable=False)
    split_strategy: Mapped[str] = mapped_column(String(40), nullable=False)
    evaluation_partition: Mapped[str] = mapped_column(String(20), nullable=False)
    outcome_name: Mapped[str] = mapped_column(String(160), nullable=False)
    primary_metric: Mapped[str] = mapped_column(String(80), nullable=False)
    secondary_metrics: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    min_sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    min_positive_events: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_negative_events: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_subgroup_size: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    min_cluster_count: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    decision_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    decision_thresholds: Mapped[list[float]] = mapped_column(JSON, nullable=False, default=list)
    bootstrap_replicates: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    forbidden_predictors: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    preprocessing_requirements: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    protocol_digest: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ValidationRun(Base):
    """Immutable evaluation result and machine-readable validation report."""
    __tablename__ = "validation_runs"
    __table_args__ = (
        CheckConstraint("sample_count >= 0", name="ck_validation_run_sample_count"),
        CheckConstraint("run_status IN ('completed', 'insufficient_sample', 'blocked')", name="ck_validation_run_status"),
        Index("ix_validation_runs_protocol_created", "protocol_id", "created_at"),
    )

    validation_run_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    protocol_id: Mapped[str] = mapped_column(ForeignKey("validation_protocols.protocol_id", ondelete="RESTRICT"), nullable=False)
    model_version_id: Mapped[str] = mapped_column(ForeignKey("model_versions.model_version_id", ondelete="RESTRICT"), nullable=False)
    prediction_run_id: Mapped[str | None] = mapped_column(ForeignKey("model_runs.run_id", ondelete="RESTRICT"))
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False)
    evaluation_partition: Mapped[str] = mapped_column(String(20), nullable=False)
    run_status: Mapped[str] = mapped_column(String(30), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    positive_events: Mapped[int | None] = mapped_column(Integer)
    negative_events: Mapped[int | None] = mapped_column(Integer)
    sample_size_status: Mapped[str] = mapped_column(String(40), nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    confidence_intervals: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    calibration: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    decision_curve: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    subgroup_results: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    leakage_report: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    partition_manifest_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    execution_environment: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class ValidationRunEvent(Base):
    __tablename__ = "validation_run_events"

    event_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    validation_run_id: Mapped[str] = mapped_column(ForeignKey("validation_runs.validation_run_id", ondelete="RESTRICT"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (ValidationProtocol, ValidationRun, ValidationRunEvent)


class IntelligenceReport(Base):
    """Immutable output from one descriptive biological-intelligence engine run."""
    __tablename__ = "intelligence_reports"
    __table_args__ = (
        CheckConstraint("engine_name IN ('age', 'molecular', 'cell', 'tissue', 'organ', 'network', 'causal', 'longitudinal')", name="ck_intelligence_engine_name"),
        CheckConstraint("run_status IN ('completed', 'insufficient_sample', 'blocked')", name="ck_intelligence_run_status"),
        Index("ix_intelligence_reports_dataset_created", "dataset_id", "created_at"),
        Index("ix_intelligence_reports_engine_created", "engine_name", "created_at"),
        Index("ix_intelligence_reports_report_digest", "report_digest"),
    )

    run_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    engine_name: Mapped[str] = mapped_column(String(30), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(40), nullable=False)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False)
    input_measurement_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    run_status: Mapped[str] = mapped_column(String(30), nullable=False)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    requested_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (IntelligenceReport, MissingnessRecord)


class MechanisticModelRecord(Base):
    """Versioned, immutable mechanistic model definition."""
    __tablename__ = "mechanistic_models"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_mechanistic_model_name_version"),
        Index("ix_mechanistic_models_created", "created_at"),
    )

    model_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    purpose: Mapped[str] = mapped_column(String(500), nullable=False)
    definition_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    definition_digest: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    linked_mechanism_codes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    engine_version: Mapped[str] = mapped_column(String(40), nullable=False, default="0.2.0")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class MechanisticRunRecord(Base):
    """Immutable ODE simulation and local sensitivity report."""
    __tablename__ = "mechanistic_runs"
    __table_args__ = (
        Index("ix_mechanistic_runs_model_created", "model_id", "created_at"),
        Index("ix_mechanistic_runs_dataset_created", "dataset_id", "created_at"),
    )

    run_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    model_id: Mapped[str] = mapped_column(ForeignKey("mechanistic_models.model_id", ondelete="RESTRICT"), nullable=False)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False)
    initial_conditions: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False)
    parameter_values: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False)
    timepoints: Mapped[list[float]] = mapped_column(JSON, nullable=False)
    run_parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    result_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (MechanisticModelRecord, MechanisticRunRecord)


class BiologicalNetworkNode(Base):
    """Immutable, provenance-aware biological entity registry entry."""
    __tablename__ = "biological_network_nodes"
    __table_args__ = (
        CheckConstraint("node_type IN ('gene','protein','metabolite','cell_type','process','organ','system','phenotype')", name="ck_bionode_type"),
        Index("ix_bionode_type_label", "node_type", "label"),
    )
    node_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    node_type: Mapped[str] = mapped_column(String(30), nullable=False)
    organism_code: Mapped[str] = mapped_column(String(40), nullable=False, default="unknown")
    taxon_id: Mapped[str | None] = mapped_column(String(30))
    identifiers: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)
    domain_codes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkEdge(Base):
    """Immutable relation; evidence class is deliberately distinct from causality."""
    __tablename__ = "biological_network_edges"
    __table_args__ = (
        CheckConstraint("relation_type IN ('physical_interaction','catalysis','regulation','association','coexpression','transport','process_membership','organ_cross_talk')", name="ck_bioedge_relation"),
        CheckConstraint("evidence_class IN ('experimental','curated_database','computational','literature','hypothesis')", name="ck_bioedge_evidence_class"),
        CheckConstraint("causal_status IN ('observed_interaction','association_only','causal_hypothesis','causal_supported','unknown')", name="ck_bioedge_causal_status"),
        CheckConstraint("effect_polarity IN ('positive','negative','unknown','not_applicable')", name="ck_bioedge_polarity"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="ck_bioedge_confidence"),
        Index("ix_bioedge_source_target", "source_node_id", "target_node_id"),
    )
    edge_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    source_node_id: Mapped[str] = mapped_column(ForeignKey("biological_network_nodes.node_id", ondelete="RESTRICT"), nullable=False)
    target_node_id: Mapped[str] = mapped_column(ForeignKey("biological_network_nodes.node_id", ondelete="RESTRICT"), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(40), nullable=False)
    directed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    effect_polarity: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    evidence_class: Mapped[str] = mapped_column(String(30), nullable=False)
    causal_status: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")
    confidence: Mapped[float | None] = mapped_column(Float)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    evidence_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    context: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (BiologicalNetworkNode, BiologicalNetworkEdge)


class BiologicalNetwork(Base):
    """Stable identity for a curated network; content lives in immutable versions."""
    __tablename__ = "biological_networks"
    network_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkVersion(Base):
    """Immutable point-in-time snapshot of selected registry nodes and edges."""
    __tablename__ = "biological_network_versions"
    __table_args__ = (
        CheckConstraint("version_number >= 1", name="ck_bionetwork_version_positive"),
        UniqueConstraint("network_id", "version_number", name="uq_bionetwork_version_number"),
        Index("ix_bionetwork_versions_created", "network_id", "created_at"),
    )
    network_version_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    network_id: Mapped[str] = mapped_column(ForeignKey("biological_networks.network_id", ondelete="RESTRICT"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    snapshot_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    change_summary: Mapped[str] = mapped_column(String(2000), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkEvidence(Base):
    """Additional independently traceable evidence attached to a registered edge."""
    __tablename__ = "biological_network_evidence"
    __table_args__ = (
        CheckConstraint("source_type IN ('doi','pmid','url','database_id','internal_reference')", name="ck_bionevidence_source_type"),
        CheckConstraint("evidence_class IN ('experimental','curated_database','computational','literature','hypothesis')", name="ck_bionevidence_class"),
        CheckConstraint("evidence_direction IN ('supports','contradicts','unclear')", name="ck_bionevidence_direction"),
        CheckConstraint("evidence_level IN ('E0','E1','E2','E3','E4','E5','E6')", name="ck_bionevidence_level"),
        CheckConstraint("study_design IN ('interventional_experimental','observational','in_vitro','in_silico','systematic_review','database_curated','case_report','unknown')", name="ck_bionevidence_study_design"),
        CheckConstraint("claim_scope IN ('direct_observation','statistical_association','mechanistic_hypothesis','causal_evidence','unknown')", name="ck_bionevidence_claim_scope"),
        CheckConstraint("claim_scope <> 'causal_evidence' OR (evidence_class <> 'hypothesis' AND study_design IN ('interventional_experimental','in_vitro','systematic_review') AND causal_inference_basis IS NOT NULL AND length(causal_inference_basis) >= 20)", name="ck_bionevidence_causal_scope"),
        CheckConstraint("causal_inference_basis IS NULL OR claim_scope IN ('causal_evidence','mechanistic_hypothesis')", name="ck_bionevidence_causal_basis_scope"),
        Index("ix_bionevidence_edge_created", "edge_id", "created_at"),
    )
    evidence_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    edge_id: Mapped[str] = mapped_column(ForeignKey("biological_network_edges.edge_id", ondelete="RESTRICT"), nullable=False)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(1000), nullable=False)
    evidence_class: Mapped[str] = mapped_column(String(30), nullable=False)
    evidence_direction: Mapped[str] = mapped_column(String(20), nullable=False, default="unclear")
    evidence_level: Mapped[str] = mapped_column(String(2), nullable=False, default="E0")
    study_design: Mapped[str] = mapped_column(String(40), nullable=False, default="unknown")
    claim_scope: Mapped[str] = mapped_column(String(40), nullable=False, default="unknown")
    causal_inference_basis: Mapped[str | None] = mapped_column(Text)
    domain_codes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    mechanism_codes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    study_context: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    source_release: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkEvidenceReview(Base):
    """Append-only curator assessment of one evidence item."""
    __tablename__ = "biological_network_evidence_reviews"
    __table_args__ = (
        CheckConstraint("review_decision IN ('supports','contradicts','uncertain')", name="ck_bioreview_decision"),
        CheckConstraint("quality_assessment IN ('high','moderate','low','very_low','not_assessed')", name="ck_bioreview_quality"),
        CheckConstraint("review_status IN ('accepted','needs_revision','rejected')", name="ck_bioreview_status"),
        Index("ix_bioreview_evidence_created", "evidence_id", "created_at"),
    )
    review_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False)
    review_decision: Mapped[str] = mapped_column(String(20), nullable=False)
    quality_assessment: Mapped[str] = mapped_column(String(20), nullable=False, default="not_assessed")
    review_status: Mapped[str] = mapped_column(String(20), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    reviewer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkImportBatch(Base):
    """Quarantined import batch; staging never silently mutates the biological registry."""
    __tablename__ = "biological_network_import_batches"
    __table_args__ = (
        CheckConstraint("source_catalog IN ('reactome','string_db','biogrid','kegg','gene_ontology','generic')", name="ck_bioimport_catalog"),
        CheckConstraint("data_format IN ('json','csv','tsv')", name="ck_bioimport_format"),
        CheckConstraint("record_count >= 1 AND record_count <= 500", name="ck_bioimport_record_count"),
        Index("ix_bioimport_catalog_created", "source_catalog", "created_at"),
    )
    import_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    source_catalog: Mapped[str] = mapped_column(String(30), nullable=False)
    source_release: Mapped[str] = mapped_column(String(120), nullable=False)
    source_uri: Mapped[str | None] = mapped_column(String(1000))
    data_format: Mapped[str] = mapped_column(String(10), nullable=False)
    payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    mapping_profile: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False)
    staged_records: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalNetwork, BiologicalNetworkVersion, BiologicalNetworkEvidence,
    BiologicalNetworkEvidenceReview, BiologicalNetworkImportBatch,
)




class BiologicalNetworkImportLicenseReview(Base):
    """Append-only curator assessment of permitted ingestion and source obligations."""
    __tablename__ = "biological_network_import_license_reviews"
    __table_args__ = (
        CheckConstraint("decision IN ('approved_for_ingestion','blocked','needs_clarification')", name="ck_bioimport_license_decision"),
        Index("ix_bioimport_license_batch_created", "import_id", "created_at"),
    )
    review_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False)
    decision: Mapped[str] = mapped_column(String(30), nullable=False)
    license_name: Mapped[str] = mapped_column(String(200), nullable=False)
    license_reference: Mapped[str] = mapped_column(String(1000), nullable=False)
    terms_checked: Mapped[bool] = mapped_column(Boolean, nullable=False)
    ingestion_permitted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    redistribution_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    derivative_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    attribution_required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    attribution_text: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkImportMapping(Base):
    """Immutable proposed mapping from one staged source record to a canonical entity."""
    __tablename__ = "biological_network_import_mappings"
    __table_args__ = (
        CheckConstraint("canonical_entity_type IN ('node','edge','evidence')", name="ck_bioimport_mapping_entity_type"),
        CheckConstraint("mapping_status IN ('new','matched','ambiguous','unmapped','conflict')", name="ck_bioimport_mapping_status"),
        CheckConstraint("mapping_strategy IN ('exact_identifier','cross_reference','label_candidate','manual')", name="ck_bioimport_mapping_strategy"),
        CheckConstraint("record_index >= 0", name="ck_bioimport_mapping_record_index"),
        Index("ix_bioimport_mapping_batch_record", "import_id", "record_index"),
    )
    mapping_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False)
    record_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_identifier: Mapped[str] = mapped_column(String(300), nullable=False)
    canonical_entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    canonical_entity_id: Mapped[str | None] = mapped_column(String(120))
    mapping_status: Mapped[str] = mapped_column(String(20), nullable=False)
    mapping_strategy: Mapped[str] = mapped_column(String(30), nullable=False)
    proposed_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    source_record_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkImportMappingReview(Base):
    """Append-only independent approval/rejection of a mapping proposal."""
    __tablename__ = "biological_network_import_mapping_reviews"
    __table_args__ = (
        CheckConstraint("decision IN ('approve','reject','request_changes')", name="ck_bioimport_mapping_review_decision"),
        Index("ix_bioimport_mapping_review_created", "mapping_id", "created_at"),
    )
    review_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    mapping_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_mappings.mapping_id", ondelete="RESTRICT"), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    # V4.2.0 binds curator decisions to the exact source and comparison snapshot.
    # Nullable only for legacy review rows created before this release.
    source_record_digest: Mapped[str | None] = mapped_column(String(64))
    comparison_digest: Mapped[str | None] = mapped_column(String(64))
    reviewed_source_record: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    reviewed_canonical_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkImportPromotion(Base):
    """Immutable record of canonical entities created from approved import mappings."""
    __tablename__ = "biological_network_import_promotions"
    promotion_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False)
    mapping_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    lineage_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    license_review_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_license_reviews.review_id", ondelete="RESTRICT"), nullable=False)
    promoted_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkProvenanceLineage(Base):
    """Immutable source-to-canonical lineage for each promoted node, edge, or evidence."""
    __tablename__ = "biological_network_provenance_lineage"
    __table_args__ = (
        CheckConstraint("canonical_entity_type IN ('node','edge','evidence')", name="ck_biolineage_entity_type"),
        Index("ix_biolineage_entity", "canonical_entity_type", "canonical_entity_id"),
        Index("ix_biolineage_import", "import_id", "created_at"),
        UniqueConstraint("mapping_id", name="uq_biolineage_mapping"),
    )
    lineage_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    promotion_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_promotions.promotion_id", ondelete="RESTRICT"), nullable=False)
    license_review_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_license_reviews.review_id", ondelete="RESTRICT"), nullable=False)
    import_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False)
    mapping_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_mappings.mapping_id", ondelete="RESTRICT"), nullable=False)
    canonical_entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    canonical_entity_id: Mapped[str] = mapped_column(String(120), nullable=False)
    source_catalog: Mapped[str] = mapped_column(String(30), nullable=False)
    source_release: Mapped[str] = mapped_column(String(120), nullable=False)
    source_record_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    source_identifier: Mapped[str] = mapped_column(String(300), nullable=False)
    mapping_strategy: Mapped[str] = mapped_column(String(30), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalNetworkImportLicenseReview, BiologicalNetworkImportMapping, BiologicalNetworkImportMappingReview,
    BiologicalNetworkImportPromotion, BiologicalNetworkProvenanceLineage,
)


class BiologicalIdentifierNamespace(Base):
    """Curated namespace profile used to normalize and validate compact identifiers."""
    __tablename__ = "biological_identifier_namespaces"
    __table_args__ = (
        CheckConstraint("registry_status IN ('provisional','active','deprecated')", name="ck_bionamespace_status"),
        CheckConstraint("length(prefix) >= 1", name="ck_bionamespace_prefix_nonempty"),
    )
    prefix: Mapped[str] = mapped_column(String(60), primary_key=True)
    namespace_name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    accession_pattern: Mapped[str] = mapped_column(String(500), nullable=False, default=r"^.+$")
    allowed_node_types: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    case_sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    taxon_scope_id: Mapped[str | None] = mapped_column(String(30))
    uri_pattern: Mapped[str | None] = mapped_column(String(1000))
    registry_status: Mapped[str] = mapped_column(String(20), nullable=False, default="provisional")
    source_reference: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEntityIdentifier(Base):
    """Curated, unique cross-reference assertion for a canonical network node."""
    __tablename__ = "biological_entity_identifiers"
    __table_args__ = (
        UniqueConstraint("namespace_prefix", "accession", name="uq_bioidentifier_namespace_accession"),
        Index("ix_bioidentifier_node", "node_id", "created_at"),
    )
    identifier_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    node_id: Mapped[str] = mapped_column(ForeignKey("biological_network_nodes.node_id", ondelete="RESTRICT"), nullable=False)
    namespace_prefix: Mapped[str] = mapped_column(ForeignKey("biological_identifier_namespaces.prefix", ondelete="RESTRICT"), nullable=False)
    accession: Mapped[str] = mapped_column(String(300), nullable=False)
    canonical_curie: Mapped[str] = mapped_column(String(400), nullable=False, unique=True)
    source_reference: Mapped[str] = mapped_column(String(1000), nullable=False)
    source_release: Mapped[str | None] = mapped_column(String(120))
    assertion_basis: Mapped[str] = mapped_column(String(30), nullable=False, default="curator_reviewed")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalTaxon(Base):
    """Locally curated taxonomy record; it is not an automatically refreshed NCBI mirror."""
    __tablename__ = "biological_taxa"
    __table_args__ = (
        CheckConstraint("length(taxon_id) >= 1", name="ck_biotaxon_id_nonempty"),
        Index("ix_biotaxon_name", "scientific_name"),
    )
    taxon_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    scientific_name: Mapped[str] = mapped_column(String(300), nullable=False)
    rank: Mapped[str] = mapped_column(String(80), nullable=False, default="unknown")
    parent_taxon_id: Mapped[str | None] = mapped_column(ForeignKey("biological_taxa.taxon_id", ondelete="RESTRICT"))
    source_release: Mapped[str] = mapped_column(String(120), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEntitySynonym(Base):
    """A lexical alternative, explicitly distinct from an identifier or identity assertion."""
    __tablename__ = "biological_entity_synonyms"
    __table_args__ = (
        CheckConstraint("synonym_type IN ('exact','related','broad','narrow')", name="ck_biosynonym_type"),
        Index("ix_biosynonym_node", "node_id", "created_at"),
    )
    synonym_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    node_id: Mapped[str] = mapped_column(ForeignKey("biological_network_nodes.node_id", ondelete="RESTRICT"), nullable=False)
    synonym: Mapped[str] = mapped_column(String(300), nullable=False)
    synonym_type: Mapped[str] = mapped_column(String(20), nullable=False)
    language_code: Mapped[str] = mapped_column(String(20), nullable=False, default="en")
    taxon_id: Mapped[str | None] = mapped_column(ForeignKey("biological_taxa.taxon_id", ondelete="RESTRICT"))
    source_reference: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEntitySynonymReview(Base):
    """Independent curator decision on a proposed synonym; no lexical auto-merge."""
    __tablename__ = "biological_entity_synonym_reviews"
    __table_args__ = (
        CheckConstraint("decision IN ('accept','reject','request_changes')", name="ck_biosynonym_review_decision"),
        Index("ix_biosynonym_review_synonym", "synonym_id", "created_at"),
    )
    review_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    synonym_id: Mapped[str] = mapped_column(ForeignKey("biological_entity_synonyms.synonym_id", ondelete="RESTRICT"), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalIdentifierValidation(Base):
    """Append-only result of a deterministic, local cross-reference validation."""
    __tablename__ = "biological_identifier_validations"
    __table_args__ = (
        CheckConstraint("validation_status IN ('matched','not_found','unknown_namespace','invalid_curie','invalid_accession','incompatible_node_type','incompatible_taxon','taxon_unverified','ambiguous','duplicate_conflict')", name="ck_bioidentifier_validation_status"),
        Index("ix_bioidentifier_validation_created", "created_at"),
    )
    validation_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    raw_identifier: Mapped[str] = mapped_column(String(500), nullable=False)
    canonical_curie: Mapped[str | None] = mapped_column(String(400))
    namespace_prefix: Mapped[str | None] = mapped_column(String(60))
    accession: Mapped[str | None] = mapped_column(String(300))
    requested_node_type: Mapped[str | None] = mapped_column(String(30))
    requested_taxon_id: Mapped[str | None] = mapped_column(String(30))
    validation_status: Mapped[str] = mapped_column(String(30), nullable=False)
    candidate_node_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    requested_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalIdentifierNamespace, BiologicalEntityIdentifier, BiologicalTaxon,
    BiologicalEntitySynonym, BiologicalEntitySynonymReview, BiologicalIdentifierValidation,
)

class BiologicalExternalReferenceFetch(Base):
    """Immutable snapshot of a bounded query to an allow-listed public reference API."""
    __tablename__ = "biological_external_reference_fetches"
    __table_args__ = (
        CheckConstraint("source_catalog IN ('hgnc','uniprot','reactome')", name="ck_external_fetch_catalog"),
        CheckConstraint("fetch_status IN ('success','not_found','rate_limited','source_error','invalid_response','timeout','too_large')", name="ck_external_fetch_status"),
        CheckConstraint("response_count >= 0", name="ck_external_fetch_response_count"),
        Index("ix_external_fetch_lookup", "source_catalog", "query_type", "query_value", "fetched_at"),
        Index("ix_external_fetch_digest", "response_digest"),
    )
    fetch_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    source_catalog: Mapped[str] = mapped_column(String(30), nullable=False)
    query_type: Mapped[str] = mapped_column(String(30), nullable=False)
    query_value: Mapped[str] = mapped_column(String(200), nullable=False)
    requested_uri: Mapped[str] = mapped_column(String(1000), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    fetch_status: Mapped[str] = mapped_column(String(30), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    source_release: Mapped[str] = mapped_column(String(120), nullable=False, default="unreported")
    source_release_date: Mapped[str | None] = mapped_column(String(80))
    response_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    response_digest: Mapped[str | None] = mapped_column(String(64))
    response_json: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(60))
    error_summary: Mapped[str | None] = mapped_column(String(1000))
    retry_after: Mapped[str | None] = mapped_column(String(120))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    requested_by: Mapped[str] = mapped_column(String(120), nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (BiologicalExternalReferenceFetch,)


class BiologicalExternalStagingBridge(Base):
    """Immutable transformation record linking one external snapshot to one quarantined import batch."""
    __tablename__ = "biological_external_staging_bridges"
    __table_args__ = (
        CheckConstraint("source_catalog IN ('hgnc','uniprot','reactome')", name="ck_external_bridge_catalog"),
        CheckConstraint("record_count >= 1 AND record_count <= 500", name="ck_external_bridge_record_count"),
        UniqueConstraint("fetch_id", name="uq_external_bridge_fetch"),
        UniqueConstraint("import_id", name="uq_external_bridge_import"),
        Index("ix_external_bridge_created", "created_at"),
    )
    bridge_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    fetch_id: Mapped[str] = mapped_column(ForeignKey("biological_external_reference_fetches.fetch_id", ondelete="RESTRICT"), nullable=False)
    import_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False)
    source_catalog: Mapped[str] = mapped_column(String(30), nullable=False)
    source_release: Mapped[str] = mapped_column(String(120), nullable=False)
    source_response_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    staged_payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    transform_version: Mapped[str] = mapped_column(String(30), nullable=False)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False)
    transformation_report: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (BiologicalExternalStagingBridge,)


class BiologicalExternalStagingWorkflow(Base):
    """Append-only orchestration report bound to exact snapshot and staging digests."""
    __tablename__ = "biological_external_staging_workflows"
    __table_args__ = (
        ForeignKeyConstraint(["bridge_id"], ["biological_external_staging_bridges.bridge_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["import_id"], ["biological_network_import_batches.import_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["fetch_id"], ["biological_external_reference_fetches.fetch_id"], ondelete="RESTRICT"),
        Index("ix_external_workflow_bridge_created", "bridge_id", "created_at"),
        Index("ix_external_workflow_import", "import_id", "created_at"),
        CheckConstraint("record_count >= 1 AND record_count <= 500", name="ck_external_workflow_record_count"),
    )
    workflow_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    bridge_id: Mapped[str] = mapped_column(String(120), nullable=False)
    import_id: Mapped[str] = mapped_column(String(120), nullable=False)
    fetch_id: Mapped[str] = mapped_column(String(120), nullable=False)
    source_catalog: Mapped[str] = mapped_column(String(30), nullable=False)
    source_release: Mapped[str] = mapped_column(String(120), nullable=False)
    source_response_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    staged_payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    workflow_version: Mapped[str] = mapped_column(String(30), nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False)
    mapping_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    workflow_report: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (BiologicalExternalStagingWorkflow,)



class BiologicalNetworkImportQualityReport(Base):
    """Immutable process-quality report for one curated import batch."""
    __tablename__ = "biological_network_import_quality_reports"
    __table_args__ = (
        CheckConstraint("mapping_count >= 0 AND mapping_count <= 10000", name="ck_bioimport_quality_mapping_count"),
        Index("ix_bioimport_quality_batch_created", "import_id", "created_at"),
    )
    report_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False)
    source_payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    mapping_count: Mapped[int] = mapped_column(Integer, nullable=False)
    quality_report: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    generated_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (BiologicalNetworkImportQualityReport,)

class BiologicalNetworkPromotionReadinessEvaluation(Base):
    """Append-only dry-run report explaining whether an import scope can be promoted."""
    __tablename__ = "biological_network_promotion_readiness_evaluations"
    __table_args__ = (
        CheckConstraint("readiness_status IN ('ready','blocked')", name="ck_biopromotion_readiness_status"),
        CheckConstraint("mapping_count >= 1 AND mapping_count <= 500", name="ck_biopromotion_readiness_count"),
        Index("ix_biopromotion_readiness_import_created", "import_id", "created_at"),
    )
    evaluation_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False)
    source_payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluation_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    readiness_status: Mapped[str] = mapped_column(String(20), nullable=False)
    mapping_count: Mapped[int] = mapped_column(Integer, nullable=False)
    mapping_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    evaluation_report: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (BiologicalNetworkPromotionReadinessEvaluation,)

class BiologicalNetworkPromotionExecutionPlan(Base):
    """Immutable execution plan bound to one exact, successful readiness evaluation."""
    __tablename__ = "biological_network_promotion_execution_plans"
    __table_args__ = (
        CheckConstraint("mapping_count >= 1 AND mapping_count <= 500", name="ck_biopromo_plan_count"),
        Index("ix_biopromo_plan_import_created", "import_id", "created_at"),
    )
    plan_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False)
    evaluation_id: Mapped[str] = mapped_column(ForeignKey("biological_network_promotion_readiness_evaluations.evaluation_id", ondelete="RESTRICT"), nullable=False)
    evaluation_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    source_payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    mapping_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    mapping_count: Mapped[int] = mapped_column(Integer, nullable=False)
    plan_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalNetworkPromotionExecutionEvent(Base):
    """Append-only, hash-chained event ledger for execution and reconciliation."""
    __tablename__ = "biological_network_promotion_execution_events"
    __table_args__ = (
        CheckConstraint("sequence_no >= 1", name="ck_biopromo_event_sequence"),
        CheckConstraint("event_type IN ('started','item_promoted','completed','blocked','failed','reconciled_completed','reconciled_no_mutation','reconciled_partial')", name="ck_biopromo_event_type"),
        UniqueConstraint("execution_id", "sequence_no", name="uq_biopromo_event_execution_sequence"),
        Index("ix_biopromo_event_execution", "execution_id", "sequence_no"),
        Index("ix_biopromo_event_plan", "plan_id", "created_at"),
    )
    event_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    execution_id: Mapped[str] = mapped_column(String(120), nullable=False)
    plan_id: Mapped[str] = mapped_column(ForeignKey("biological_network_promotion_execution_plans.plan_id", ondelete="RESTRICT"), nullable=False)
    import_id: Mapped[str] = mapped_column(ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False)
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    event_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    previous_event_digest: Mapped[str | None] = mapped_column(String(64))
    event_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalNetworkPromotionExecutionPlan, BiologicalNetworkPromotionExecutionEvent,
)


class BiologicalNetworkPromotionExecutionIdempotency(Base):
    """Immutable idempotency key registry for promotion requests."""
    __tablename__ = "biological_network_promotion_execution_idempotency"
    __table_args__ = (
        Index("ix_biopromo_idempotency_plan_created", "plan_id", "created_at"),
    )
    idempotency_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("biological_network_promotion_execution_plans.plan_id", ondelete="RESTRICT"), nullable=False)
    execution_id: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (BiologicalNetworkPromotionExecutionIdempotency,)


class BiologicalNetworkPromotionExecutionLease(Base):
    """Mutable operational lease; immutable ledger events remain the audit record."""
    __tablename__ = "biological_network_promotion_execution_leases"
    __table_args__ = (
        UniqueConstraint("execution_id", name="uq_biopromo_lease_execution"),
        Index("ix_biopromo_lease_expiry", "lease_expires_at"),
    )
    plan_id: Mapped[str] = mapped_column(ForeignKey("biological_network_promotion_execution_plans.plan_id", ondelete="RESTRICT"), primary_key=True)
    execution_id: Mapped[str] = mapped_column(String(120), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(ForeignKey("biological_network_promotion_execution_idempotency.idempotency_key", ondelete="RESTRICT"), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)






class BiologicalOperationalCheck(Base):
    """Immutable operational integrity/readiness check result; not a biological assessment."""
    __tablename__ = "biological_operational_checks"
    __table_args__ = (
        CheckConstraint(
            "check_type IN ('ledger_integrity','database_readiness','backup_verification','restore_drill')",
            name="ck_bio_operational_check_type",
        ),
        CheckConstraint("status IN ('pass','warning','fail')", name="ck_bio_operational_check_status"),
        Index("ix_bio_operational_check_type_created", "check_type", "created_at"),
    )
    check_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    check_type: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    executed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (BiologicalOperationalCheck,)


class BiologicalOperationalSLOPolicy(Base):
    """Mutable operator-owned service-level objectives; operational, never biological."""
    __tablename__ = "biological_operational_slo_policies"
    __table_args__ = (
        CheckConstraint("window_hours BETWEEN 1 AND 720", name="ck_bio_slo_window"),
        CheckConstraint("promotion_success_target >= 0 AND promotion_success_target <= 1", name="ck_bio_slo_success_target"),
        CheckConstraint("p95_duration_target_seconds > 0", name="ck_bio_slo_p95_target"),
        CheckConstraint("backup_max_age_hours BETWEEN 1 AND 8760", name="ck_bio_slo_backup_age"),
    )
    policy_id: Mapped[str] = mapped_column(String(80), primary_key=True, default="default")
    window_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    promotion_success_target: Mapped[float] = mapped_column(Float, nullable=False, default=0.95)
    p95_duration_target_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=300.0)
    backup_max_age_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[str] = mapped_column(String(120), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class BiologicalBackupPolicy(Base):
    """Mutable schedule definition. A system scheduler invokes the one-shot runner."""
    __tablename__ = "biological_backup_policies"
    __table_args__ = (
        CheckConstraint("interval_hours BETWEEN 1 AND 8760", name="ck_bio_backup_interval"),
        CheckConstraint("retention_count BETWEEN 1 AND 1000", name="ck_bio_backup_retention"),
        Index("ix_bio_backup_policy_due", "enabled", "next_run_at"),
    )
    policy_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    interval_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    retention_count: Mapped[int] = mapped_column(Integer, nullable=False, default=14)
    backup_dir: Mapped[str] = mapped_column(String(500), nullable=False)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class BiologicalBackupRun(Base):
    """Mutable operational execution status for scheduled full-database backups."""
    __tablename__ = "biological_backup_runs"
    __table_args__ = (
        CheckConstraint("status IN ('started','succeeded','failed')", name="ck_bio_backup_run_status"),
        Index("ix_bio_backup_run_policy_started", "policy_id", "started_at"),
    )
    run_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    policy_id: Mapped[str] = mapped_column(ForeignKey("biological_backup_policies.policy_id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    backup_file: Mapped[str | None] = mapped_column(String(500))
    manifest_file: Mapped[str | None] = mapped_column(String(500))
    sha256: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(String(1000))
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)


class BiologicalAlertOutbox(Base):
    """Mutable delivery outbox with deduplication and bounded retry metadata."""
    __tablename__ = "biological_alert_outbox"
    __table_args__ = (
        CheckConstraint("severity IN ('info','warning','critical')", name="ck_bio_alert_severity"),
        CheckConstraint("status IN ('pending','sent','failed','suppressed')", name="ck_bio_alert_status"),
        CheckConstraint("attempt_count BETWEEN 0 AND 20", name="ck_bio_alert_attempts"),
        UniqueConstraint("dedupe_key", name="uq_bio_alert_dedupe_key"),
        Index("ix_bio_alert_outbox_delivery", "status", "next_attempt_at"),
    )
    alert_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    alert_code: Mapped[str] = mapped_column(String(120), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(200), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalCapacityAssessment(Base):
    """Immutable database capacity and query-profile assessment; descriptive only."""
    __tablename__ = "biological_capacity_assessments"
    __table_args__ = (
        CheckConstraint("status IN ('pass','warning','insufficient_data')", name="ck_bio_capacity_assessment_status"),
        Index("ix_bio_capacity_assessment_created", "created_at"),
    )
    assessment_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalRetentionSimulation(Base):
    """Immutable preview of eligible operational records; it never deletes data."""
    __tablename__ = "biological_retention_simulations"
    __table_args__ = (
        CheckConstraint("table_name = 'biological_alert_outbox'", name="ck_bio_retention_allowed_table"),
        CheckConstraint("candidate_count >= 0", name="ck_bio_retention_candidate_count"),
        Index("ix_bio_retention_simulation_created", "created_at"),
    )
    simulation_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    table_name: Mapped[str] = mapped_column(String(120), nullable=False)
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalCapacityAssessment, BiologicalRetentionSimulation,
)


class BiologicalDataContract(Base):
    """Versioned, immutable contract describing a MEDUSA data resource."""
    __tablename__ = "biological_data_contracts"
    __table_args__ = (
        CheckConstraint("status IN ('draft','active','deprecated')", name="ck_bio_data_contract_status"),
        UniqueConstraint("resource_type", "contract_version", name="uq_bio_data_contract_resource_version"),
        Index("ix_bio_data_contract_resource_created", "resource_type", "created_at"),
    )
    contract_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    contract_version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    contract_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    contract_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    supersedes_contract_id: Mapped[str | None] = mapped_column(
        ForeignKey("biological_data_contracts.contract_id", ondelete="RESTRICT")
    )
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalDataClassification(Base):
    """Append-only classification attestation for a dataset or governed resource."""
    __tablename__ = "biological_data_classifications"
    __table_args__ = (
        CheckConstraint("classification IN ('synthetic','public_authorized','restricted_pseudonymized')", name="ck_bio_data_classification_type"),
        CheckConstraint("access_status IN ('pending','approved','denied')", name="ck_bio_data_classification_access"),
        Index("ix_bio_data_classification_resource", "resource_type", "resource_id", "created_at"),
    )
    classification_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(160), nullable=False)
    classification: Mapped[str] = mapped_column(String(40), nullable=False)
    access_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    basis: Mapped[str] = mapped_column(String(80), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    license_reference: Mapped[str | None] = mapped_column(String(1000))
    authorization_reference: Mapped[str | None] = mapped_column(String(1000))
    governance_reference: Mapped[str | None] = mapped_column(String(1000))
    terms_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    supersedes_classification_id: Mapped[str | None] = mapped_column(
        ForeignKey("biological_data_classifications.classification_id", ondelete="RESTRICT")
    )
    declared_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalGovernanceAssessment(Base):
    """Immutable point-in-time governance/integrity assessment; not a legal or ethics certification."""
    __tablename__ = "biological_governance_assessments"
    __table_args__ = (
        CheckConstraint("status IN ('pass','warning','fail','insufficient_data')", name="ck_bio_governance_assessment_status"),
        Index("ix_bio_governance_assessment_created", "created_at"),
    )
    assessment_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalDataContract, BiologicalDataClassification, BiologicalGovernanceAssessment,
)

class BiologicalKnowledgeGraphAssessment(Base):
    """Immutable scientific evidence/knowledge-graph governance assessment."""
    __tablename__ = "biological_knowledge_graph_assessments"
    __table_args__ = (
        CheckConstraint("status IN ('pass','warning','fail','insufficient_data')", name="ck_bio_kg_assessment_status"),
        Index("ix_bio_kg_assessment_created", "created_at"),
    )
    assessment_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (BiologicalKnowledgeGraphAssessment,)


class BiologicalMechanismMapSnapshot(Base):
    """Immutable curated snapshot of mechanism-centered and cross-domain evidence context."""
    __tablename__ = "biological_mechanism_map_snapshots"
    __table_args__ = (
        CheckConstraint("scope_type IN ('mechanism','cross_domain','combined')", name="ck_biomech_map_scope"),
        Index("ix_biomech_map_created", "created_at"),
    )
    snapshot_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    scope_type: Mapped[str] = mapped_column(String(30), nullable=False)
    filters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    snapshot_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalMechanisticHypothesisCandidate(Base):
    """Non-executable research hypothesis candidate derived from reviewed cross-domain context."""
    __tablename__ = "biological_mechanistic_hypothesis_candidates"
    __table_args__ = (
        CheckConstraint("candidate_status IN ('blocked_conflicting_evidence','requires_more_evidence','eligible_for_model_design_review')", name="ck_biomech_candidate_status"),
        CheckConstraint("context_classification IN ('registered_cross_organ_edge','cross_domain_edge')", name="ck_biomech_candidate_context"),
        UniqueConstraint("candidate_id", "input_digest", name="uq_biomech_candidate_input"),
        Index("ix_biomech_candidate_edge", "edge_id", "created_at"),
    )
    candidate_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    edge_id: Mapped[str] = mapped_column(ForeignKey("biological_network_edges.edge_id", ondelete="RESTRICT"), nullable=False)
    mechanism_code: Mapped[str] = mapped_column(ForeignKey("mechanisms.mechanism_code", ondelete="RESTRICT"), nullable=False)
    source_domain_code: Mapped[str] = mapped_column(ForeignKey("biological_domains.domain_id", ondelete="RESTRICT"), nullable=False)
    target_domain_code: Mapped[str] = mapped_column(ForeignKey("biological_domains.domain_id", ondelete="RESTRICT"), nullable=False)
    context_classification: Mapped[str] = mapped_column(String(40), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(40), nullable=False)
    registered_causal_status: Mapped[str] = mapped_column(String(30), nullable=False)
    candidate_status: Mapped[str] = mapped_column(String(50), nullable=False)
    hypothesis_statement: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    review_context_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    supporting_evidence_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    contradictory_evidence_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    missing_requirements: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalMechanismMapSnapshot, BiologicalMechanisticHypothesisCandidate,
)


class BiologicalEvidenceContext(Base):
    """Immutable aggregate study context for one evidence item; never an individual-level record."""
    __tablename__ = "biological_evidence_contexts"
    __table_args__ = (
        CheckConstraint("life_stage IN ('prenatal','neonatal','juvenile','adult','middle_aged','aged','very_old','mixed','unknown')", name="ck_bioevctx_life_stage"),
        CheckConstraint("age_unit IN ('day','week','month','year','unknown')", name="ck_bioevctx_age_unit"),
        CheckConstraint("age_min IS NULL OR age_min >= 0", name="ck_bioevctx_age_min"),
        CheckConstraint("age_max IS NULL OR age_max >= 0", name="ck_bioevctx_age_max"),
        CheckConstraint("age_min IS NULL OR age_max IS NULL OR age_max >= age_min", name="ck_bioevctx_age_range"),
        CheckConstraint("(age_min IS NULL AND age_max IS NULL) OR age_unit <> 'unknown'", name="ck_bioevctx_age_unit_required"),
        CheckConstraint("study_population IN ('in_vivo','in_vitro','ex_vivo','organoid','in_silico','mixed','unknown')", name="ck_bioevctx_population"),
        CheckConstraint("temporal_design IN ('cross_sectional','longitudinal','repeated_cross_sectional','time_series','unknown')", name="ck_bioevctx_temporal_design"),
        CheckConstraint("intervention_category IN ('none','pharmacological','genetic','dietary','exercise','surgical','environmental','other','unknown')", name="ck_bioevctx_intervention"),
        CheckConstraint("time_unit IN ('hour','day','week','month','year','unknown')", name="ck_bioevctx_time_unit"),
        CheckConstraint("time_from_baseline IS NULL OR time_from_baseline >= 0", name="ck_bioevctx_time_value"),
        CheckConstraint("time_from_baseline IS NULL OR time_unit <> 'unknown'", name="ck_bioevctx_time_unit_required"),
        CheckConstraint("follow_up_duration IS NULL OR follow_up_duration >= 0", name="ck_bioevctx_followup_value"),
        CheckConstraint("follow_up_duration IS NULL OR time_unit <> 'unknown'", name="ck_bioevctx_followup_unit_required"),
        CheckConstraint("timepoint_order IS NULL OR timepoint_order >= 0", name="ck_bioevctx_timepoint_order"),
        CheckConstraint("study_period_start_year IS NULL OR study_period_start_year BETWEEN 1800 AND 2200", name="ck_bioevctx_period_start"),
        CheckConstraint("study_period_end_year IS NULL OR study_period_end_year BETWEEN 1800 AND 2200", name="ck_bioevctx_period_end"),
        CheckConstraint("study_period_start_year IS NULL OR study_period_end_year IS NULL OR study_period_end_year >= study_period_start_year", name="ck_bioevctx_period_range"),
        CheckConstraint("sample_size IS NULL OR sample_size >= 1", name="ck_bioevctx_sample_size"),
        UniqueConstraint("evidence_id", "context_digest", name="uq_bioevctx_evidence_digest"),
        Index("ix_bioevctx_taxon_domain", "taxon_id", "domain_code"),
        Index("ix_bioevctx_tissue_lifestage", "tissue_label", "life_stage"),
        Index("ix_bioevctx_evidence_time", "evidence_id", "timepoint_order"),
    )
    context_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False)
    taxon_id: Mapped[str | None] = mapped_column(ForeignKey("biological_taxa.taxon_id", ondelete="RESTRICT"))
    domain_code: Mapped[str | None] = mapped_column(ForeignKey("biological_domains.domain_id", ondelete="RESTRICT"))
    tissue_label: Mapped[str | None] = mapped_column(String(200))
    tissue_ontology_id: Mapped[str | None] = mapped_column(String(120))
    cell_type_label: Mapped[str | None] = mapped_column(String(200))
    cell_type_ontology_id: Mapped[str | None] = mapped_column(String(120))
    life_stage: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")
    age_min: Mapped[float | None] = mapped_column(Float)
    age_max: Mapped[float | None] = mapped_column(Float)
    age_unit: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    study_population: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    temporal_design: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")
    intervention_category: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")
    intervention_label: Mapped[str | None] = mapped_column(String(300))
    timepoint_label: Mapped[str | None] = mapped_column(String(160))
    timepoint_order: Mapped[int | None] = mapped_column(Integer)
    time_from_baseline: Mapped[float | None] = mapped_column(Float)
    follow_up_duration: Mapped[float | None] = mapped_column(Float)
    time_unit: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    study_period_start_year: Mapped[int | None] = mapped_column(Integer)
    study_period_end_year: Mapped[int | None] = mapped_column(Integer)
    sample_size: Mapped[int | None] = mapped_column(Integer)
    context_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalContextStratificationAssessment(Base):
    """Immutable descriptive stratification report; not a meta-analysis or causal estimate."""
    __tablename__ = "biological_context_stratification_assessments"
    __table_args__ = (
        CheckConstraint("status IN ('descriptive','warning','insufficient_data')", name="ck_bioctx_assessment_status"),
        Index("ix_bioctx_assessment_created", "created_at"),
    )
    assessment_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    filters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalEvidenceContext, BiologicalContextStratificationAssessment,
)


class BiologicalContextOntologyMapping(Base):
    """Curated cross-reference candidate for tissue, cell-type or taxon-specific life-stage terms."""
    __tablename__ = "biological_context_ontology_mappings"
    __table_args__ = (
        CheckConstraint("mapping_kind IN ('tissue','cell_type','life_stage')", name="ck_bioconmap_kind"),
        CheckConstraint("mapping_relation IN ('exact','narrower','broader','related')", name="ck_bioconmap_relation"),
        CheckConstraint("mapping_kind <> 'life_stage' OR taxon_id IS NOT NULL", name="ck_bioconmap_lifestage_taxon"),
        CheckConstraint("length(source_identifier) > 0 AND length(target_identifier) > 0", name="ck_bioconmap_identifiers"),
        Index("ix_bioconmap_source", "mapping_kind", "source_namespace", "source_identifier"),
        Index("ix_bioconmap_target", "mapping_kind", "target_namespace", "target_identifier"),
    )
    mapping_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    mapping_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    source_namespace: Mapped[str] = mapped_column(String(60), nullable=False)
    source_identifier: Mapped[str] = mapped_column(String(160), nullable=False)
    source_label: Mapped[str] = mapped_column(String(300), nullable=False)
    target_namespace: Mapped[str] = mapped_column(String(60), nullable=False)
    target_identifier: Mapped[str] = mapped_column(String(160), nullable=False)
    target_label: Mapped[str] = mapped_column(String(300), nullable=False)
    mapping_relation: Mapped[str] = mapped_column(String(20), nullable=False)
    taxon_id: Mapped[str | None] = mapped_column(ForeignKey("biological_taxa.taxon_id", ondelete="RESTRICT"))
    source_reference: Mapped[str] = mapped_column(String(1000), nullable=False)
    mapping_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalContextOntologyMappingReview(Base):
    """Append-only independent review; latest decision controls mapping eligibility."""
    __tablename__ = "biological_context_ontology_mapping_reviews"
    __table_args__ = (
        CheckConstraint("decision IN ('accepted','rejected','needs_revision')", name="ck_bioconmap_review_decision"),
        Index("ix_bioconmap_review_mapping", "mapping_id", "created_at"),
    )
    review_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    mapping_id: Mapped[str] = mapped_column(ForeignKey("biological_context_ontology_mappings.mapping_id", ondelete="RESTRICT"), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reviewer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalCohortFlowRecord(Base):
    """Aggregate cohort flow and missingness only; never stores participant-level records."""
    __tablename__ = "biological_cohort_flow_records"
    __table_args__ = (
        CheckConstraint("missingness_mechanism IN ('not_reported','unknown','MCAR_suspected','MAR_suspected','MNAR_suspected')", name="ck_biocohort_missingness_mechanism"),
        CheckConstraint("temporal_design IN ('cross_sectional','longitudinal','repeated_cross_sectional','time_series','unknown')", name="ck_biocohort_temporal_design"),
        CheckConstraint("screened_n IS NULL OR screened_n >= 0", name="ck_biocohort_screened"),
        CheckConstraint("eligible_n IS NULL OR eligible_n >= 0", name="ck_biocohort_eligible"),
        CheckConstraint("enrolled_n IS NULL OR enrolled_n >= 0", name="ck_biocohort_enrolled"),
        CheckConstraint("baseline_n IS NULL OR baseline_n >= 0", name="ck_biocohort_baseline"),
        CheckConstraint("followed_up_n IS NULL OR followed_up_n >= 0", name="ck_biocohort_followed"),
        CheckConstraint("completed_n IS NULL OR completed_n >= 0", name="ck_biocohort_completed"),
        CheckConstraint("analyzed_n IS NULL OR analyzed_n >= 0", name="ck_biocohort_analyzed"),
        UniqueConstraint("evidence_id", "cohort_code", name="uq_biocohort_evidence_cohort"),
        Index("ix_biocohort_evidence", "evidence_id", "created_at"),
    )
    flow_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False)
    cohort_code: Mapped[str] = mapped_column(String(120), nullable=False)
    temporal_design: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")
    screened_n: Mapped[int | None] = mapped_column(Integer)
    eligible_n: Mapped[int | None] = mapped_column(Integer)
    enrolled_n: Mapped[int | None] = mapped_column(Integer)
    baseline_n: Mapped[int | None] = mapped_column(Integer)
    followed_up_n: Mapped[int | None] = mapped_column(Integer)
    completed_n: Mapped[int | None] = mapped_column(Integer)
    analyzed_n: Mapped[int | None] = mapped_column(Integer)
    missingness_by_variable: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    missingness_mechanism: Mapped[str] = mapped_column(String(24), nullable=False, default="not_reported")
    missingness_basis: Mapped[str] = mapped_column(Text, nullable=False, default="")
    denominator_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    flow_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalCohortComparabilityAssessment(Base):
    """Immutable descriptive cohort-context comparison; never a pooling/meta-analysis result."""
    __tablename__ = "biological_cohort_comparability_assessments"
    __table_args__ = (
        CheckConstraint("status IN ('contextually_comparable','partially_contextually_comparable','contextually_not_comparable','insufficient_context')", name="ck_biocohort_assessment_status"),
        Index("ix_biocohort_assessment_created", "created_at"),
    )
    assessment_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    evidence_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalContextOntologyMapping, BiologicalContextOntologyMappingReview,
    BiologicalCohortFlowRecord, BiologicalCohortComparabilityAssessment,
)


# ---- V4.14.0: evidence harmonization and study-level quality signals ----

class BiologicalOntologyReleaseRecord(Base):
    """Immutable versioned provenance record for an ontology release used by MEDUSA."""
    __tablename__ = "biological_ontology_release_records"
    __table_args__ = (
        UniqueConstraint("ontology_code", "release_version", name="uq_bioontology_release_version"),
        CheckConstraint("length(ontology_code) >= 2 AND length(release_version) >= 1", name="ck_bioontology_release_ids"),
        Index("ix_bioontology_release_created", "ontology_code", "created_at"),
    )
    release_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    ontology_code: Mapped[str] = mapped_column(String(80), nullable=False)
    ontology_name: Mapped[str] = mapped_column(String(200), nullable=False)
    release_version: Mapped[str] = mapped_column(String(80), nullable=False)
    release_date: Mapped[str | None] = mapped_column(String(30))
    source_uri: Mapped[str] = mapped_column(String(1000), nullable=False)
    license_reference: Mapped[str] = mapped_column(String(1000), nullable=False)
    source_content_digest: Mapped[str | None] = mapped_column(String(64))
    release_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalContextOntologyReleaseUse(Base):
    """Immutable statement that a reviewed mapping was interpreted against a specific ontology release."""
    __tablename__ = "biological_context_ontology_release_uses"
    __table_args__ = (
        UniqueConstraint("mapping_id", "release_id", name="uq_bioontology_mapping_release_use"),
        Index("ix_bioontology_release_use_mapping", "mapping_id", "created_at"),
    )
    use_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    mapping_id: Mapped[str] = mapped_column(ForeignKey("biological_context_ontology_mappings.mapping_id", ondelete="RESTRICT"), nullable=False)
    release_id: Mapped[str] = mapped_column(ForeignKey("biological_ontology_release_records.release_id", ondelete="RESTRICT"), nullable=False)
    mapping_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    use_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalCohortStageDetail(Base):
    """Aggregate, stage-specific numerator and denominator as reported by a study."""
    __tablename__ = "biological_cohort_stage_details"
    __table_args__ = (
        CheckConstraint("stage_code IN ('screened','eligible','enrolled','randomized','baseline','followed_up','treated','completed','analyzed','safety_population','per_protocol','other')", name="ck_biocohort_stage_code"),
        CheckConstraint("stage_order >= 0", name="ck_biocohort_stage_order"),
        CheckConstraint("stage_count >= 0 AND denominator >= 1 AND stage_count <= denominator", name="ck_biocohort_stage_counts"),
        CheckConstraint("unit_of_analysis IN ('participants','animals','samples','specimens','visits','cells','records','other')", name="ck_biocohort_stage_unit"),
        UniqueConstraint("flow_id", "stage_code", "visit_code", "unit_of_analysis", name="uq_biocohort_stage_flow_visit"),
        Index("ix_biocohort_stage_flow_order", "flow_id", "stage_order"),
    )
    stage_record_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    flow_id: Mapped[str] = mapped_column(ForeignKey("biological_cohort_flow_records.flow_id", ondelete="RESTRICT"), nullable=False)
    stage_code: Mapped[str] = mapped_column(String(30), nullable=False)
    stage_label: Mapped[str] = mapped_column(String(160), nullable=False)
    stage_order: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_count: Mapped[int] = mapped_column(Integer, nullable=False)
    denominator: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_of_analysis: Mapped[str] = mapped_column(String(20), nullable=False)
    visit_code: Mapped[str | None] = mapped_column(String(120))
    denominator_basis: Mapped[str] = mapped_column(Text, nullable=False)
    source_locator: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    stage_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalCohortVisitMissingness(Base):
    """Aggregate variable-level missingness at a named visit; no participant-level rows."""
    __tablename__ = "biological_cohort_visit_missingness"
    __table_args__ = (
        CheckConstraint("visit_order >= 0", name="ck_biocohort_visit_order"),
        CheckConstraint("time_unit IN ('day','week','month','year','unknown')", name="ck_biocohort_visit_time_unit"),
        CheckConstraint("expected_n >= 1 AND observed_n >= 0 AND missing_n >= 0 AND not_assessed_n >= 0 AND observed_n + missing_n + not_assessed_n = expected_n", name="ck_biocohort_visit_missing_counts"),
        CheckConstraint("missing_reason IN ('not_reported','not_collected','assay_failure','participant_unavailable','withdrawal','administrative','unknown')", name="ck_biocohort_visit_missing_reason"),
        UniqueConstraint("flow_id", "visit_code", "variable_code", name="uq_biocohort_visit_variable"),
        Index("ix_biocohort_visit_flow_order", "flow_id", "visit_order"),
    )
    missingness_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    flow_id: Mapped[str] = mapped_column(ForeignKey("biological_cohort_flow_records.flow_id", ondelete="RESTRICT"), nullable=False)
    visit_code: Mapped[str] = mapped_column(String(120), nullable=False)
    visit_label: Mapped[str] = mapped_column(String(160), nullable=False)
    visit_order: Mapped[int] = mapped_column(Integer, nullable=False)
    time_from_baseline: Mapped[float | None] = mapped_column(Float)
    time_unit: Mapped[str] = mapped_column(String(10), nullable=False, default="unknown")
    variable_code: Mapped[str] = mapped_column(String(120), nullable=False)
    expected_n: Mapped[int] = mapped_column(Integer, nullable=False)
    observed_n: Mapped[int] = mapped_column(Integer, nullable=False)
    missing_n: Mapped[int] = mapped_column(Integer, nullable=False)
    not_assessed_n: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_reason: Mapped[str] = mapped_column(String(30), nullable=False)
    denominator_basis: Mapped[str] = mapped_column(Text, nullable=False)
    source_locator: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    record_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalStudyQualityAssessment(Base):
    """Study-level, domain-specific signals; deliberately has no composite quality score."""
    __tablename__ = "biological_study_quality_assessments"
    __table_args__ = (
        CheckConstraint("assessment_status IN ('descriptive','warning','insufficient_information')", name="ck_biostudy_quality_status"),
        Index("ix_biostudy_quality_evidence", "evidence_id", "created_at"),
    )
    assessment_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False)
    framework_code: Mapped[str] = mapped_column(String(80), nullable=False)
    framework_version: Mapped[str] = mapped_column(String(40), nullable=False)
    assessment_status: Mapped[str] = mapped_column(String(30), nullable=False)
    signals_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    applicability_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    limitations_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalOntologyReleaseRecord, BiologicalContextOntologyReleaseUse,
    BiologicalCohortStageDetail, BiologicalCohortVisitMissingness,
    BiologicalStudyQualityAssessment,
)


class BiologicalStudyAppraisal(Base):
    """Immutable study-design-specific appraisal, captured per evidence result and reviewer."""
    __tablename__ = "biological_study_appraisals"
    __table_args__ = (
        CheckConstraint("assessment_kind IN ('reporting_completeness','external_risk_of_bias_capture','methodological_appraisal','reproducibility_appraisal')", name="ck_bio_study_appraisal_kind"),
        CheckConstraint("assessment_status IN ('descriptive','warning','insufficient_information')", name="ck_bio_study_appraisal_status"),
        Index("ix_bio_study_appraisal_evidence_profile", "evidence_id", "profile_code", "created_at"),
        Index("ix_bio_study_appraisal_target", "evidence_id", "target_result"),
    )
    assessment_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False)
    profile_code: Mapped[str] = mapped_column(String(100), nullable=False)
    profile_version: Mapped[str] = mapped_column(String(40), nullable=False)
    assessment_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    assessment_status: Mapped[str] = mapped_column(String(30), nullable=False)
    framework_code: Mapped[str] = mapped_column(String(80), nullable=False)
    framework_name: Mapped[str] = mapped_column(String(160), nullable=False)
    framework_version: Mapped[str] = mapped_column(String(80), nullable=False)
    framework_status: Mapped[str] = mapped_column(String(50), nullable=False)
    framework_reference_url: Mapped[str | None] = mapped_column(String(1000))
    study_design: Mapped[str] = mapped_column(String(40), nullable=False)
    claim_scope_at_assessment: Mapped[str] = mapped_column(String(40), nullable=False)
    target_result: Mapped[str] = mapped_column(String(500), nullable=False)
    external_tool_variant: Mapped[str | None] = mapped_column(String(120))
    domains_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    limitations_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    assessor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalStudyAppraisalComparison(Base):
    """Immutable reviewer-divergence report; no automatic consensus is inferred."""
    __tablename__ = "biological_study_appraisal_comparisons"
    __table_args__ = (
        CheckConstraint("assessment_count >= 2 AND assessment_count <= 10", name="ck_bio_appraisal_comparison_count"),
        Index("ix_bio_appraisal_comparison_evidence", "evidence_id", "created_at"),
    )
    comparison_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False)
    profile_code: Mapped[str] = mapped_column(String(100), nullable=False)
    target_result: Mapped[str] = mapped_column(String(500), nullable=False)
    assessment_count: Mapped[int] = mapped_column(Integer, nullable=False)
    assessment_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalStudyAppraisalSensitivity(Base):
    """Immutable best-/worst-case scenario counts for unknown appraisal domains."""
    __tablename__ = "biological_study_appraisal_sensitivities"
    __table_args__ = (
        Index("ix_bio_appraisal_sensitivity_evidence", "evidence_id", "created_at"),
    )
    sensitivity_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False)
    assessment_id: Mapped[str] = mapped_column(ForeignKey("biological_study_appraisals.assessment_id", ondelete="RESTRICT"), nullable=False)
    scenario_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    result_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalStudyAppraisal, BiologicalStudyAppraisalComparison, BiologicalStudyAppraisalSensitivity,
)


class BiologicalEvidenceResult(Base):
    """Immutable result-level extraction; distinct results from one evidence source stay separate."""
    __tablename__ = "biological_evidence_results"
    __table_args__ = (
        CheckConstraint("result_role IN ('primary','secondary','exploratory','safety','other')", name="ck_bio_result_role"),
        CheckConstraint("analysis_population IN ('intention_to_treat','per_protocol','as_treated','complete_case','full_analysis_set','observed_case','unknown')", name="ck_bio_result_analysis_population"),
        CheckConstraint("effect_measure IN ('mean_difference','standardized_mean_difference','median_difference','risk_ratio','odds_ratio','hazard_ratio','rate_ratio','incidence_rate','proportion','correlation','other','not_estimated')", name="ck_bio_result_effect_measure"),
        CheckConstraint("estimate IS NULL OR estimate = estimate", name="ck_bio_result_estimate_finite_sqlite"),
        CheckConstraint("standard_error IS NULL OR standard_error >= 0", name="ck_bio_result_se_nonnegative"),
        CheckConstraint("sample_size_total IS NULL OR sample_size_total > 0", name="ck_bio_result_sample_size_positive"),
        CheckConstraint("(ci_lower IS NULL AND ci_upper IS NULL) OR (ci_lower IS NOT NULL AND ci_upper IS NOT NULL AND ci_lower <= ci_upper)", name="ck_bio_result_ci_bounds"),
        CheckConstraint("timepoint_value IS NULL OR timepoint_value >= 0", name="ck_bio_result_timepoint_nonnegative"),
        Index("ix_bio_result_evidence_role", "evidence_id", "result_role", "created_at"),
        Index("ix_bio_result_outcome", "outcome_ontology_system", "outcome_ontology_code"),
    )
    result_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False)
    result_role: Mapped[str] = mapped_column(String(20), nullable=False)
    result_label: Mapped[str] = mapped_column(String(500), nullable=False)
    source_locator: Mapped[str] = mapped_column(String(500), nullable=False)
    population_description: Mapped[str] = mapped_column(Text, nullable=False)
    population_taxon_id: Mapped[str | None] = mapped_column(String(30))
    exposure_or_intervention: Mapped[str] = mapped_column(String(500), nullable=False)
    comparator: Mapped[str] = mapped_column(String(500), nullable=False)
    outcome_label: Mapped[str] = mapped_column(String(300), nullable=False)
    outcome_ontology_system: Mapped[str | None] = mapped_column(String(120))
    outcome_ontology_code: Mapped[str | None] = mapped_column(String(160))
    timepoint_label: Mapped[str] = mapped_column(String(160), nullable=False, default="not_reported")
    timepoint_value: Mapped[float | None] = mapped_column(Float)
    timepoint_unit: Mapped[str | None] = mapped_column(String(40))
    analysis_population: Mapped[str] = mapped_column(String(30), nullable=False, default="unknown")
    effect_measure: Mapped[str] = mapped_column(String(40), nullable=False)
    estimate: Mapped[float | None] = mapped_column(Float)
    standard_error: Mapped[float | None] = mapped_column(Float)
    ci_lower: Mapped[float | None] = mapped_column(Float)
    ci_upper: Mapped[float | None] = mapped_column(Float)
    ci_level: Mapped[float | None] = mapped_column(Float)
    p_value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(80), nullable=False)
    sample_size_total: Mapped[int | None] = mapped_column(Integer)
    sample_size_exposure: Mapped[int | None] = mapped_column(Integer)
    sample_size_comparator: Mapped[int | None] = mapped_column(Integer)
    events_exposure: Mapped[int | None] = mapped_column(Integer)
    events_comparator: Mapped[int | None] = mapped_column(Integer)
    contrast_direction: Mapped[str] = mapped_column(String(40), nullable=False, default="unknown")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceResultAppraisalLink(Base):
    """Immutable link between a precise extracted result and its study appraisal."""
    __tablename__ = "biological_evidence_result_appraisal_links"
    __table_args__ = (
        UniqueConstraint("result_id", "assessment_id", name="uq_bio_result_appraisal_link"),
        Index("ix_bio_result_appraisal_link_result", "result_id", "created_at"),
    )
    link_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    result_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_results.result_id", ondelete="RESTRICT"), nullable=False)
    assessment_id: Mapped[str] = mapped_column(ForeignKey("biological_study_appraisals.assessment_id", ondelete="RESTRICT"), nullable=False)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False)
    appraisal_input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    result_input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    link_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisReadiness(Base):
    """Immutable result-set compatibility report; never a meta-analysis or pooled estimate."""
    __tablename__ = "biological_evidence_synthesis_readiness"
    __table_args__ = (
        CheckConstraint("result_count >= 2 AND result_count <= 30", name="ck_bio_synthesis_result_count"),
        CheckConstraint("readiness_status IN ('candidate_for_human_synthesis_review','partially_comparable','not_comparable','insufficient_information')", name="ck_bio_synthesis_readiness_status"),
        Index("ix_bio_synthesis_readiness_created", "created_at"),
    )
    assessment_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    result_count: Mapped[int] = mapped_column(Integer, nullable=False)
    result_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    readiness_status: Mapped[str] = mapped_column(String(50), nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    input_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    report_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalEvidenceResult, BiologicalEvidenceResultAppraisalLink, BiologicalEvidenceSynthesisReadiness,
)


class BiologicalEvidenceSynthesisProtocolVersion(Base):
    """Immutable, versioned protocol definition for a future evidence synthesis."""
    __tablename__ = "biological_evidence_synthesis_protocol_versions"
    __table_args__ = (
        UniqueConstraint("protocol_id", "protocol_version", name="uq_bio_synthesis_protocol_version"),
        CheckConstraint("review_type IN ('systematic_review','scoping_review','rapid_review','living_review','evidence_map','other')", name="ck_bio_synthesis_protocol_review_type"),
        CheckConstraint("question_framework IN ('PICO','PECO','PCC','SPIDER','PICo','other')", name="ck_bio_synthesis_protocol_question_framework"),
        CheckConstraint("protocol_status IN ('draft','registered','finalized_without_registration')", name="ck_bio_synthesis_protocol_status"),
        CheckConstraint("screening_policy IN ('single_reviewer','dual_independent','dual_independent_with_adjudication')", name="ck_bio_synthesis_protocol_screening_policy"),
        Index("ix_bio_synthesis_protocol_logical_id", "protocol_id", "created_at"),
    )
    protocol_version_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    protocol_id: Mapped[str] = mapped_column(String(120), nullable=False)
    protocol_version: Mapped[str] = mapped_column(String(40), nullable=False)
    protocol_title: Mapped[str] = mapped_column(String(500), nullable=False)
    review_type: Mapped[str] = mapped_column(String(40), nullable=False)
    question_framework: Mapped[str] = mapped_column(String(20), nullable=False)
    question_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    inclusion_criteria_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    exclusion_criteria_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    primary_outcomes_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    secondary_outcomes_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    eligible_study_designs_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    target_domains_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    protocol_status: Mapped[str] = mapped_column(String(40), nullable=False, default="draft")
    screening_policy: Mapped[str] = mapped_column(String(50), nullable=False, default="dual_independent_with_adjudication")
    registration_reference: Mapped[str | None] = mapped_column(String(1000))
    registration_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    supersedes_protocol_version_id: Mapped[str | None] = mapped_column(ForeignKey("biological_evidence_synthesis_protocol_versions.protocol_version_id", ondelete="RESTRICT"))
    protocol_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisProtocolAmendment(Base):
    """Append-only record of why a protocol version was superseded."""
    __tablename__ = "biological_evidence_synthesis_protocol_amendments"
    __table_args__ = (
        UniqueConstraint("successor_protocol_version_id", name="uq_bio_synthesis_protocol_amendment_successor"),
        Index("ix_bio_synthesis_protocol_amendment_protocol", "protocol_id", "created_at"),
    )
    amendment_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    protocol_id: Mapped[str] = mapped_column(String(120), nullable=False)
    predecessor_protocol_version_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_protocol_versions.protocol_version_id", ondelete="RESTRICT"), nullable=False)
    successor_protocol_version_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_protocol_versions.protocol_version_id", ondelete="RESTRICT"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    reason_category: Mapped[str] = mapped_column(String(40), nullable=False)
    timing_relative_to_results: Mapped[str] = mapped_column(String(40), nullable=False)
    changed_fields_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    amendment_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisAnalysisPlan(Base):
    """Immutable, protocol-bound analysis plan; it is a plan, not an executed analysis."""
    __tablename__ = "biological_evidence_synthesis_analysis_plans"
    __table_args__ = (
        UniqueConstraint("protocol_version_id", name="uq_bio_synthesis_analysis_plan_protocol_version"),
        CheckConstraint("synthesis_approach IN ('narrative','descriptive','meta_analysis_if_eligible','not_planned')", name="ck_bio_synthesis_analysis_approach"),
        CheckConstraint("statistical_model IN ('random_effects','fixed_effects','not_specified','not_applicable')", name="ck_bio_synthesis_statistical_model"),
        CheckConstraint("plan_status = 'finalized'", name="ck_bio_synthesis_analysis_plan_status"),
        Index("ix_bio_synthesis_analysis_plan_protocol", "protocol_version_id"),
    )
    plan_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    protocol_version_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_protocol_versions.protocol_version_id", ondelete="RESTRICT"), nullable=False)
    protocol_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    synthesis_approach: Mapped[str] = mapped_column(String(40), nullable=False)
    planned_effect_measures_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    statistical_model: Mapped[str] = mapped_column(String(30), nullable=False)
    heterogeneity_methods_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    missing_data_strategy: Mapped[str] = mapped_column(String(50), nullable=False)
    missing_data_assumptions: Mapped[str] = mapped_column(Text, nullable=False)
    dependence_handling: Mapped[str] = mapped_column(String(50), nullable=False)
    unit_harmonization: Mapped[str] = mapped_column(String(60), nullable=False)
    subgroup_plan_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    sensitivity_plan_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    small_study_effects_plan: Mapped[str] = mapped_column(Text, nullable=False)
    multiplicity_plan: Mapped[str] = mapped_column(Text, nullable=False)
    planned_software: Mapped[str] = mapped_column(String(300), nullable=False)
    analysis_code_digest: Mapped[str | None] = mapped_column(String(128))
    plan_status: Mapped[str] = mapped_column(String(20), nullable=False)
    plan_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisProtocolSelection(Base):
    """Immutable reviewer-level screening decision tied to an exact result digest."""
    __tablename__ = "biological_evidence_synthesis_protocol_selections"
    __table_args__ = (
        UniqueConstraint("protocol_version_id", "result_id", "screening_stage", "screening_round", "reviewer_id", name="uq_bio_synthesis_selection_reviewer_round"),
        CheckConstraint("screening_stage IN ('title_abstract','full_text','adjudication')", name="ck_bio_synthesis_selection_stage"),
        CheckConstraint("decision IN ('include','exclude','awaiting_full_text','unclear','duplicate_record')", name="ck_bio_synthesis_selection_decision"),
        CheckConstraint("screening_round >= 1", name="ck_bio_synthesis_selection_round"),
        Index("ix_bio_synthesis_selection_protocol_result", "protocol_version_id", "result_id", "created_at"),
    )
    selection_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    protocol_version_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_protocol_versions.protocol_version_id", ondelete="RESTRICT"), nullable=False)
    protocol_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    result_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_results.result_id", ondelete="RESTRICT"), nullable=False)
    result_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    screening_stage: Mapped[str] = mapped_column(String(30), nullable=False)
    screening_round: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    decision: Mapped[str] = mapped_column(String(30), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    exclusion_reason: Mapped[str | None] = mapped_column(Text)
    reviewer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    selection_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisProtocolSelectionSnapshot(Base):
    """Immutable freeze of explicit full-text/adjudicated decisions and result digests."""
    __tablename__ = "biological_evidence_synthesis_protocol_selection_snapshots"
    __table_args__ = (Index("ix_bio_synthesis_selection_snapshot_protocol", "protocol_version_id", "created_at"),)
    snapshot_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    protocol_version_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_protocol_versions.protocol_version_id", ondelete="RESTRICT"), nullable=False)
    protocol_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    plan_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_analysis_plans.plan_id", ondelete="RESTRICT"), nullable=False)
    plan_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    selected_result_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    decision_records_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    selection_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisPreflightPackage(Base):
    """Immutable, snapshot-bound synthesis input package and preflight report."""
    __tablename__ = "biological_evidence_synthesis_preflight_packages"
    __table_args__ = (Index("ix_bio_synthesis_preflight_snapshot", "snapshot_id", "created_at"),)
    package_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_protocol_selection_snapshots.snapshot_id", ondelete="RESTRICT"), nullable=False)
    snapshot_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    preflight_status: Mapped[str] = mapped_column(String(40), nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    package_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisExecution(Base):
    """Immutable, provenance-bound record of a restricted descriptive execution."""
    __tablename__ = "biological_evidence_synthesis_executions"
    __table_args__ = (
        Index("ix_bio_synthesis_execution_package", "package_id", "created_at"),
        CheckConstraint("execution_status IN ('completed','completed_with_restrictions')", name="ck_bio_synthesis_execution_status"),
    )
    execution_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    package_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_preflight_packages.package_id", ondelete="RESTRICT"), nullable=False)
    package_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_protocol_selection_snapshots.snapshot_id", ondelete="RESTRICT"), nullable=False)
    snapshot_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    protocol_version_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_protocol_versions.protocol_version_id", ondelete="RESTRICT"), nullable=False)
    protocol_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    plan_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_analysis_plans.plan_id", ondelete="RESTRICT"), nullable=False)
    plan_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    method: Mapped[str] = mapped_column(String(120), nullable=False)
    method_version: Mapped[str] = mapped_column(String(40), nullable=False)
    software_versions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    output_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    output_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    execution_status: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisSimulationBenchmark(Base):
    """Immutable, synthetic-only Monte Carlo and independent-reference benchmark."""
    __tablename__ = "biological_evidence_synthesis_simulation_benchmarks"
    __table_args__ = (
        Index("ix_bio_synthesis_simulation_created", "created_at"),
        CheckConstraint("benchmark_status = 'completed'", name="ck_bio_synthesis_simulation_status"),
    )
    benchmark_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    simulation_method_version: Mapped[str] = mapped_column(String(40), nullable=False)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    software_versions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    benchmark_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    benchmark_status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisRobustnessBenchmark(Base):
    """Immutable synthetic robustness benchmark with dependence-aware scenarios."""
    __tablename__ = "biological_evidence_synthesis_robustness_benchmarks"
    __table_args__ = (Index("ix_bio_synthesis_robustness_created", "created_at"),)
    benchmark_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    robustness_method_version: Mapped[str] = mapped_column(String(40), nullable=False)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    software_versions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    benchmark_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    benchmark_status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisDependenceInferenceBenchmark(Base):
    """Immutable synthetic RVE/CR2 and working-covariance sensitivity benchmark."""
    __tablename__ = "biological_evidence_synthesis_dependence_inference_benchmarks"
    __table_args__ = (
        Index("ix_bio_synthesis_dependence_inference_created", "created_at"),
        CheckConstraint("benchmark_status = 'completed'", name="ck_bio_synthesis_dependence_inference_status"),
    )
    benchmark_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    method_version: Mapped[str] = mapped_column(String(40), nullable=False)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    software_versions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    benchmark_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    benchmark_status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisMultilevelInferenceBenchmark(Base):
    """Immutable synthetic multilevel meta-regression inference benchmark."""
    __tablename__ = "biological_evidence_synthesis_multilevel_inference_benchmarks"
    __table_args__ = (
        Index("ix_bio_synthesis_multilevel_inference_created", "created_at"),
        CheckConstraint("benchmark_status = 'completed'", name="ck_bio_synthesis_multilevel_inference_status"),
    )
    benchmark_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    method_version: Mapped[str] = mapped_column(String(40), nullable=False)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    software_versions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    benchmark_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    benchmark_status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisVarianceComponentBenchmark(Base):
    """Immutable synthetic REML variance-component/covariance benchmark."""
    __tablename__ = "biological_evidence_synthesis_variance_component_benchmarks"
    __table_args__ = (
        Index("ix_bio_synthesis_variance_component_created", "created_at"),
        CheckConstraint("benchmark_status = 'completed'", name="ck_bio_synthesis_variance_component_status"),
    )
    benchmark_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    method_version: Mapped[str] = mapped_column(String(40), nullable=False)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    software_versions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    benchmark_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    benchmark_status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisEligibilityReview(Base):
    """Immutable reviewer adjudication of study units, arms, variance and eligibility."""
    __tablename__ = "biological_evidence_synthesis_eligibility_reviews"
    __table_args__ = (Index("ix_bio_synthesis_eligibility_package", "package_id", "created_at"),)
    review_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    package_id: Mapped[str] = mapped_column(ForeignKey("biological_evidence_synthesis_preflight_packages.package_id", ondelete="RESTRICT"), nullable=False)
    package_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    review_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    review_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class BiologicalEvidenceSynthesisProfileLikelihoodBenchmark(Base):
    """Immutable synthetic profile-likelihood and identifiability benchmark."""
    __tablename__ = "biological_evidence_synthesis_profile_likelihood_benchmarks"
    __table_args__ = (
        Index("ix_bio_synthesis_profile_likelihood_created", "created_at"),
        CheckConstraint("benchmark_status = 'completed'", name="ck_bio_synthesis_profile_likelihood_status"),
    )
    benchmark_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    method_version: Mapped[str] = mapped_column(String(40), nullable=False)
    parameters_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    software_versions_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    benchmark_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    benchmark_status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    BiologicalEvidenceSynthesisProtocolVersion, BiologicalEvidenceSynthesisProtocolAmendment,
    BiologicalEvidenceSynthesisAnalysisPlan, BiologicalEvidenceSynthesisProtocolSelection,
    BiologicalEvidenceSynthesisProtocolSelectionSnapshot, BiologicalEvidenceSynthesisPreflightPackage,
    BiologicalEvidenceSynthesisExecution, BiologicalEvidenceSynthesisEligibilityReview,
    BiologicalEvidenceSynthesisSimulationBenchmark, BiologicalEvidenceSynthesisRobustnessBenchmark,
    BiologicalEvidenceSynthesisDependenceInferenceBenchmark,
    BiologicalEvidenceSynthesisMultilevelInferenceBenchmark,
    BiologicalEvidenceSynthesisVarianceComponentBenchmark,
    BiologicalEvidenceSynthesisProfileLikelihoodBenchmark,
    BiologicalModuleRun, BiologicalRunLink,
)


class TranscriptomicsAnalysis(Base):
    """Append-only, provenance-rich registration of a transcriptomics analysis."""
    __tablename__ = "transcriptomics_analyses"
    __table_args__ = (
        CheckConstraint("analysis_status IN ('completed', 'blocked', 'failed')", name="ck_transcriptomics_analysis_status"),
        CheckConstraint("data_scope IN ('synthetic', 'public_authorized')", name="ck_transcriptomics_data_scope"),
        Index("ix_transcriptomics_analyses_dataset_created", "dataset_id", "created_at"),
    )

    analysis_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False)
    analysis_status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")
    data_scope: Mapped[str] = mapped_column(String(30), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    sample_manifest_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    qc_report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    artifact_manifest_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    analysis_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class TranscriptomicsAnalysisLink(Base):
    """Append-only contextual links from a transcriptomics analysis to platform records."""
    __tablename__ = "transcriptomics_analysis_links"
    __table_args__ = (
        CheckConstraint(
            "link_kind IN ('model_component', 'evidence_context', 'variable_context')",
            name="ck_transcriptomics_analysis_link_kind",
        ),
        CheckConstraint(
            "(CASE WHEN model_version_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN claim_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN variable_code IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_transcriptomics_analysis_link_one_target",
        ),
        CheckConstraint(
            "(link_kind = 'model_component' AND model_version_id IS NOT NULL) OR "
            "(link_kind = 'evidence_context' AND claim_id IS NOT NULL) OR "
            "(link_kind = 'variable_context' AND variable_code IS NOT NULL)",
            name="ck_transcriptomics_analysis_link_target",
        ),
        Index("ix_transcriptomics_analysis_links_analysis", "analysis_id"),
    )

    link_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("transcriptomics_analyses.analysis_id", ondelete="RESTRICT"), nullable=False)
    link_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    model_version_id: Mapped[str | None] = mapped_column(ForeignKey("model_versions.model_version_id", ondelete="RESTRICT"))
    claim_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_claims.claim_id", ondelete="RESTRICT"))
    variable_code: Mapped[str | None] = mapped_column(ForeignKey("variable_definitions.variable_code", ondelete="RESTRICT"))
    relation: Mapped[str] = mapped_column(String(50), nullable=False)
    context_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    rationale: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


# The audit listener above resolves this tuple at flush time; extend it after the
# immutable transcriptomics record classes have been declared.
class TranscriptomicsInterpretiveAudit(Base):
    """Append-only cross-contrast attenuation and qualitative ODE-proxy audit record."""
    __tablename__ = "transcriptomics_interpretive_audits"
    __table_args__ = (
        CheckConstraint("audit_status IN ('completed', 'blocked')", name="ck_tx_interpretive_audit_status"),
        CheckConstraint("data_scope IN ('synthetic', 'public_authorized')", name="ck_tx_interpretive_audit_scope"),
        Index("ix_tx_interpretive_audits_analysis", "analysis_id", "created_at"),
    )

    audit_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("transcriptomics_analyses.analysis_id", ondelete="RESTRICT"), nullable=False)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False)
    baseline_run_id: Mapped[str | None] = mapped_column(ForeignKey("biological_module_runs.run_id", ondelete="RESTRICT"))
    perturbed_run_id: Mapped[str | None] = mapped_column(ForeignKey("biological_module_runs.run_id", ondelete="RESTRICT"))
    data_scope: Mapped[str] = mapped_column(String(30), nullable=False)
    audit_status: Mapped[str] = mapped_column(String(30), nullable=False, default="completed")
    baseline_contrast_id: Mapped[str] = mapped_column(String(160), nullable=False)
    perturbed_contrast_id: Mapped[str] = mapped_column(String(160), nullable=False)
    interaction_contrast_id: Mapped[str | None] = mapped_column(String(160))
    request_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    audit_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class MultiOmicsAnalysis(Base):
    """Append-only, provenance-rich registration of an Etapa 7 multi-omics bioinformatics analysis."""
    __tablename__ = "multiomics_analyses"
    __table_args__ = (
        CheckConstraint("analysis_status IN ('completed', 'blocked', 'failed')", name="ck_multiomics_analysis_status"),
        CheckConstraint(
            "data_scope IN ('synthetic', 'public_authorized', 'restricted_pseudonymized')",
            name="ck_multiomics_data_scope",
        ),
        CheckConstraint(
            "modality IN ('genomics', 'epigenomics', 'transcriptomics', 'proteomics', "
            "'metabolomics', 'lipidomics', 'single_cell', 'spatial_omics')",
            name="ck_multiomics_modality",
        ),
        Index("ix_multiomics_analyses_dataset_created", "dataset_id", "created_at"),
        Index("ix_multiomics_analyses_modality_created", "modality", "created_at"),
    )

    analysis_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False)
    modality: Mapped[str] = mapped_column(String(40), nullable=False)
    analysis_status: Mapped[str] = mapped_column(String(30), nullable=False, default="completed")
    data_scope: Mapped[str] = mapped_column(String(30), nullable=False)
    study_accession: Mapped[str] = mapped_column(String(120), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    sample_manifest_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    qc_report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    result_report_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    artifact_manifest_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    analysis_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class MultiOmicsAnalysisLink(Base):
    """Append-only contextual links from a multi-omics analysis to platform records."""
    __tablename__ = "multiomics_analysis_links"
    __table_args__ = (
        CheckConstraint(
            "link_kind IN ('model_component', 'evidence_context', 'variable_context')",
            name="ck_multiomics_analysis_link_kind",
        ),
        CheckConstraint(
            "(CASE WHEN model_version_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN claim_id IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN variable_code IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="ck_multiomics_analysis_link_one_target",
        ),
        CheckConstraint(
            "(link_kind = 'model_component' AND model_version_id IS NOT NULL) OR "
            "(link_kind = 'evidence_context' AND claim_id IS NOT NULL) OR "
            "(link_kind = 'variable_context' AND variable_code IS NOT NULL)",
            name="ck_multiomics_analysis_link_target",
        ),
        Index("ix_multiomics_analysis_links_analysis", "analysis_id"),
    )

    link_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("multiomics_analyses.analysis_id", ondelete="RESTRICT"), nullable=False)
    link_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    model_version_id: Mapped[str | None] = mapped_column(ForeignKey("model_versions.model_version_id", ondelete="RESTRICT"))
    claim_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_claims.claim_id", ondelete="RESTRICT"))
    variable_code: Mapped[str | None] = mapped_column(ForeignKey("variable_definitions.variable_code", ondelete="RESTRICT"))
    relation: Mapped[str] = mapped_column(String(50), nullable=False)
    context_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    rationale: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


IMMUTABLE_RECORD_TYPES = IMMUTABLE_RECORD_TYPES + (
    TranscriptomicsAnalysis,
    TranscriptomicsAnalysisLink,
    TranscriptomicsInterpretiveAudit,
    MultiOmicsAnalysis,
    MultiOmicsAnalysisLink,
)
