"""Marco 5 Pydantic strict request contracts for Tissue, Organ, and Inter-Organ modules."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from medusa.cellular.contracts import (
    CellularContextIn,
    CellularEvidenceIn,
    CellularEvidenceLinkIn,
    StrictModel,
)
from medusa.physiology.atlas import DOMAIN_STATE_AXES


class TissueAssayQCIn(StrictModel):
    """Etapa 10 Tissue microenvironment & ECM assay/epistemic verification flags."""

    ecm_quantification_mode: Literal[
        "atomic_force_or_rheology",
        "shg_collagen_crosslink_imaging",
        "spatial_histomorphometry",
        "mrna_ecm_signature_only",
    ] = "shg_collagen_crosslink_imaging"
    stiffness_or_crosslinking_measured: bool = True
    vascular_perfusion_measured: bool = True
    cell_composition_deconvolved: bool = True
    functional_tissue_assay_performed: bool = True
    host_safety_biocompatibility_checked: bool = True
    claims_tissue_regeneration_from_molecular_or_cell_survival_only: bool = False


class OrganAssayQCIn(StrictModel):
    """Etapa 11 Organ functional/homeostatic assay QC & age-clock boundary flags."""

    functional_assay_type: Literal[
        "direct_physiological_functional_assay",
        "stress_or_perturbation_challenge_panel",
        "combined_imaging_and_functional",
        "molecular_transcriptomic_proxy_only",
    ] = "direct_physiological_functional_assay"
    longitudinal_perturbation_present: bool = False
    homeostatic_compensators_measured: bool = True
    off_target_safety_checked: bool = True
    claims_organ_biological_age_or_score: bool = False
    claims_functional_recovery_without_functional_assay: bool = False


class InterOrganAxisQCIn(StrictModel):
    """Etapa 12 Inter-organ axis epistemology, perturbation, and systemic tradeoff flags."""

    study_context_match_verified: bool = True
    perturbation_or_rescue_present: bool = True
    systemic_functional_end_points_measured: bool = True
    claims_causal_transitivity_from_topology: bool = False
    claims_organism_benefit_from_single_organ_only: bool = False


class PhysiologyRunBaseIn(StrictModel):
    """Shared strict execution payload for Marco 5 four-layer physiological models."""

    run_id: str | None = Field(default=None, min_length=5, max_length=120)
    data_scope: Literal["synthetic_only"] = "synthetic_only"
    dataset_id: str | None = Field(default=None, min_length=2, max_length=120)
    domain_ids: list[str] = Field(default_factory=list, max_length=16)
    context: CellularContextIn
    duration: float = Field(default=10.0, gt=0.0, le=3650.0)
    dt: float = Field(default=0.02, gt=0.0, le=0.05)
    max_output_points: int = Field(default=201, ge=3, le=2000)
    initial_state: dict[str, float] = Field(default_factory=dict, max_length=12)
    parameters: dict[str, float] = Field(default_factory=dict, max_length=20)
    inputs: dict[str, float] = Field(default_factory=dict, max_length=12)
    evidence_records: list[CellularEvidenceIn] = Field(default_factory=list, max_length=40)
    claims: list[str] = Field(default_factory=list, max_length=20)
    intended_use: str = Field(default="research_exploration", min_length=3, max_length=80)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    evidence_links: list[CellularEvidenceLinkIn] = Field(default_factory=list, max_length=100)


class TissueRunIn(PhysiologyRunBaseIn):
    """Payload for Etapa 10 Tissue Microenvironment & ECM simulation."""

    assay_qc: TissueAssayQCIn = Field(default_factory=TissueAssayQCIn)


class OrganRunIn(PhysiologyRunBaseIn):
    """Payload for Etapa 11 single-organ physiological dynamics simulation."""

    assay_qc: OrganAssayQCIn = Field(default_factory=OrganAssayQCIn)


class InterOrganAxisRunIn(PhysiologyRunBaseIn):
    """Payload for Etapa 12 coupled multi-organ communication axis simulation."""

    assay_qc: InterOrganAxisQCIn = Field(default_factory=InterOrganAxisQCIn)


class DomainStateEvalIn(StrictModel):
    """Stateless evaluator input for DomainState(t) = {F, S, M, C, ECM, H, R, Q}."""

    organ_id: str = Field(min_length=2, max_length=60)
    observed_slots: dict[str, float | str] = Field(default_factory=dict, max_length=len(DOMAIN_STATE_AXES))
    simulated_slots: dict[str, float | str] = Field(default_factory=dict, max_length=len(DOMAIN_STATE_AXES))
    longitudinal_perturbation_present: bool = False
    claims_organ_age_or_composite_score: bool = False

