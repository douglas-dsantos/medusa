"""Strict Pydantic contracts for Marco 6 Intervention Hypotheses (Etapa 13) and Validation Layers 3-4 (Etapa 14)."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import Field, model_validator

from medusa.cellular.contracts import CellularContextIn, CellularEvidenceIn, CellularEvidenceLinkIn, StrictModel
from medusa.interventions.catalog import (
    INTERVENTION_MODALITY_SPECS,
    MODALITY_BY_CODE,
    SAFETY_RISK_BY_CODE,
    VALID_DOMAIN_IDS,
    VALID_MECHANISM_CODES,
    VALID_ORGAN_IDS,
)

ModalityLiteral = Literal[
    "metabolic_nutrient_modulation",
    "senomorphic_or_senolytic_perturbation",
    "mitochondrial_biogenesis_and_qc_modulation",
    "epigenetic_or_lineage_stability_modulation",
    "ecm_remodeling_and_vascular_support",
    "neuro_endocrine_or_immune_axis_modulation",
]

RiskSeverityLiteral = Literal["none", "low", "moderate", "high", "unknown"]


class InterventionSelectivityIn(StrictModel):
    expected_selectivity_rationale: str = Field(min_length=5, max_length=2000)
    selectivity_index_assumption: float = Field(ge=0.0, le=100.0)
    pleiotropy_concerns: list[str] = Field(min_length=1, max_length=20)
    compensatory_feedback_routes: list[str] = Field(default_factory=list, max_length=20)
    cell_identity_safeguard_assessed: bool = False
    durability_follow_up_planned: bool = False


class InterventionSafetyAssessmentIn(StrictModel):
    risk_code: str = Field(min_length=2, max_length=80)
    severity: RiskSeverityLiteral
    mitigation_or_monitoring: str = Field(min_length=3, max_length=1000)
    evidence_basis: str = Field(default="mechanistic_hypothesis", min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_risk_code(self) -> "InterventionSafetyAssessmentIn":
        if self.risk_code not in SAFETY_RISK_BY_CODE:
            allowed = sorted(SAFETY_RISK_BY_CODE)
            raise ValueError(f"Unknown safety risk_code '{self.risk_code}'. Allowed: {allowed}")
        return self


class NegativeEvidenceItemIn(StrictModel):
    source_id: str = Field(min_length=1, max_length=300)
    summary: str = Field(min_length=3, max_length=2000)
    context_match: Literal["direct_context", "analogous_species_or_tissue", "cross_context"] = "direct_context"
    resolution_status: Literal["unresolved", "partially_explained", "replicated_null_or_adverse"] = "unresolved"


class InterventionHypothesisRunIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=4, max_length=120)
    hypothesis_code: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=3, max_length=300)
    scientific_question: str = Field(min_length=5, max_length=2000)
    estimand_or_target_outcome: str = Field(min_length=3, max_length=1000)
    modality_code: ModalityLiteral
    intended_use: str = Field(default="research_exploration", min_length=1, max_length=120)
    context: CellularContextIn
    target_mechanism_codes: list[str] = Field(min_length=1, max_length=12)
    target_organ_ids: list[str] = Field(min_length=1, max_length=8)
    target_domain_ids: list[str] = Field(default_factory=list, max_length=16)
    off_target_organ_ids: list[str] = Field(default_factory=list, max_length=8)
    off_target_domain_ids: list[str] = Field(default_factory=list, max_length=16)
    selectivity_hypothesis: InterventionSelectivityIn
    safety_risk_assessments: list[InterventionSafetyAssessmentIn] = Field(default_factory=list, max_length=20)
    negative_and_contradictory_evidence: list[NegativeEvidenceItemIn] = Field(default_factory=list, max_length=30)
    evidence_records: list[CellularEvidenceIn] = Field(default_factory=list, max_length=40)
    evidence_links: list[CellularEvidenceLinkIn] = Field(default_factory=list, max_length=40)
    dataset_id: str | None = Field(default=None, min_length=2, max_length=120)
    physiology_or_cellular_model_code: str | None = Field(default=None, min_length=2, max_length=120)
    counterfactual_parameter_multipliers: dict[str, float] = Field(default_factory=dict)
    counterfactual_input_multipliers: dict[str, float] = Field(default_factory=dict)
    duration: float = Field(default=10.0, gt=0.0, le=100.0)
    dt: float = Field(default=0.05, gt=0.0, le=1.0)
    claims: list[str] = Field(default_factory=list, max_length=25)

    @model_validator(mode="after")
    def _validate_catalog_refs_and_multipliers(self) -> "InterventionHypothesisRunIn":
        if self.modality_code not in MODALITY_BY_CODE:
            raise ValueError(f"Unsupported modality_code: {self.modality_code}")
        bad_mech = sorted(set(self.target_mechanism_codes) - VALID_MECHANISM_CODES)
        if bad_mech:
            raise ValueError(f"Unknown mechanism codes: {bad_mech}")
        bad_org = sorted((set(self.target_organ_ids) | set(self.off_target_organ_ids)) - VALID_ORGAN_IDS)
        if bad_org:
            raise ValueError(f"Unknown organ IDs: {bad_org}")
        bad_dom = sorted((set(self.target_domain_ids) | set(self.off_target_domain_ids)) - VALID_DOMAIN_IDS)
        if bad_dom:
            raise ValueError(f"Unknown domain IDs: {bad_dom}")
        for grp_name, mapping in (
            ("counterfactual_parameter_multipliers", self.counterfactual_parameter_multipliers),
            ("counterfactual_input_multipliers", self.counterfactual_input_multipliers),
        ):
            for key, val in mapping.items():
                if not math.isfinite(val) or val < 0.25 or val > 2.0:
                    raise ValueError(f"{grp_name}['{key}']={val} must be finite within [0.25, 2.0]")
        return self


class Layer3InternalValidationIn(StrictModel):
    split_unit: Literal["participant", "study_or_institution", "row_or_sample_only", "none"]
    repeated_measures_present: bool = False
    preprocessing_fitted_on_training_only: bool = False
    external_dataset_distinct_from_training: bool = False
    calibration_assessed: bool = False
    residual_and_failure_modes_documented: bool = False
    out_of_distribution_bounds_declared: bool = False
    synthetic_only_source: bool = True
    notes: str = Field(default="", max_length=2000)


class OrthogonalFunctionalReadoutIn(StrictModel):
    assay_id: str = Field(min_length=2, max_length=160)
    readout_type: Literal[
        "protein_abundance_or_activity",
        "physiological_functional_assay",
        "histopathology_or_imaging",
        "survival_or_resilience_endpoint",
        "mrna_only_proxy",
        "simulated_proxy_only",
    ]
    context: CellularContextIn
    expected_direction: Literal["increase", "decrease", "stabilize"]
    observed_direction: Literal["increase", "decrease", "unchanged", "mixed", "opposite"]
    effect_size_reported: float | None = None
    sample_size: int = Field(ge=0, le=1000000)
    independent_cohort_or_lab: bool = False
    dataset_or_accession: str | None = Field(default=None, max_length=200)
    multiomics_analysis_id: str | None = Field(default=None, max_length=120)
    negative_or_contradictory: bool = False
    limitations: str = Field(min_length=3, max_length=2000)

    @model_validator(mode="after")
    def _validate_finite_effect_size(self) -> "OrthogonalFunctionalReadoutIn":
        if self.effect_size_reported is not None and not math.isfinite(self.effect_size_reported):
            raise ValueError("effect_size_reported must be finite")
        return self


class Layer4ExternalBiologicalIn(StrictModel):
    target_context: CellularContextIn
    protein_or_functional_assays: list[OrthogonalFunctionalReadoutIn] = Field(default_factory=list, max_length=50)
    independent_external_cohorts_count: int = Field(default=0, ge=0, le=100)
    independent_labs_count: int = Field(default=0, ge=0, le=100)
    cross_species_or_platform_compatibility_assessed: bool = False
    subgroup_fairness_or_heterogeneity_assessed: bool = False


class G5UtilitySafetyIn(StrictModel):
    benefit_risk_dossier_present: bool = False
    ethics_and_regulatory_approval_id: str | None = Field(default=None, max_length=160)
    clinical_certification_authorized: bool = False


class ValidationLayers34RunIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=4, max_length=120)
    subject_label: str = Field(min_length=3, max_length=300)
    objective: str = Field(min_length=5, max_length=2000)
    intended_use: str = Field(default="research_exploration", min_length=1, max_length=120)
    model_version_id: str = Field(min_length=2, max_length=120)
    dataset_id: str | None = Field(default=None, min_length=2, max_length=120)
    intervention_run_id: str | None = Field(default=None, min_length=4, max_length=120)
    baseline_simulation_run_id: str | None = Field(default=None, min_length=4, max_length=120)
    validation_run_id: str | None = Field(default=None, min_length=4, max_length=120)
    transcriptomics_analysis_ids: list[str] = Field(default_factory=list, max_length=20)
    multiomics_analysis_ids: list[str] = Field(default_factory=list, max_length=20)
    layer1_2_internal_verified: bool = False
    layer3_internal_checks: Layer3InternalValidationIn
    layer4_external_biological: Layer4ExternalBiologicalIn
    g5_utility_safety: G5UtilitySafetyIn = Field(default_factory=G5UtilitySafetyIn)
    evidence_records: list[CellularEvidenceIn] = Field(default_factory=list, max_length=40)
    evidence_links: list[CellularEvidenceLinkIn] = Field(default_factory=list, max_length=40)
    claims: list[str] = Field(default_factory=list, max_length=25)


assert len(INTERVENTION_MODALITY_SPECS) == 6

