from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from medusa.biology.integrated.coupled import (
    CoupledInitialState, CoupledInputs, CoupledParameters, OUTPUT_UNITS,
    simulate_coupled,
)
from medusa.biology.integrated.identifiability import (
    DEFAULT_PERTURBATION_SCENARIOS,
    OBSERVATION_LAYERS,
    analyze_identifiability_design,
    compare_observation_identifiability,
    evaluate_sensitivity_envelope,
    resolve_observables,
    validate_parameter_names,
    validate_sample_fractions,
)
from medusa.biology.integrated.perturbation import (
    AttenuationModifiers,
    simulate_paired_attenuation_probe,
)
from medusa.biology.integrated.practical_identifiability import (
    CANDIDATE_LAB_ASSAYS,
    compare_practical_identifiability_layers,
    rank_experimental_assay_designs,
)
from medusa.biology.integrated.design_optimizer import (
    DEFAULT_OPTIMIZED_STRESS_LEVELS,
    evaluate_multi_stress_practical_identifiability,
    optimize_sequential_assay_schedule,
    sweep_practical_identifiability_noise,
    validate_noise_sd_levels,
    validate_stress_levels,
)
from medusa.biology.integrated.epistasis_design import (
    evaluate_minimal_assay_budget,
    evaluate_perturbation_mode_discriminability,
)
from medusa.biology.integrated.hypothesis_identifiability import (
    DEFAULT_FRONTIER_SAMPLE_FRACTIONS,
    evaluate_hypothesis_discrimination,
    evaluate_joint_nuisance_identifiability_frontier,
)
from medusa.biology.integrated.washout_recovery_design import (
    evaluate_washout_hypothesis_discrimination,
    evaluate_washout_recovery_frontier,
)
from medusa.biology.integrated.heteroscedastic_washout_design import (
    evaluate_compact_washout_pareto_frontier,
    evaluate_heteroscedastic_gls_reallocation,
)
from medusa.biology.integrated.covariance_robust_washout_design import (
    evaluate_covariance_aware_gls_design,
    evaluate_integer_and_robust_washout_design,
)
from medusa.biology.integrated.covariance_monte_carlo_design import (
    evaluate_covariance_mc_design_verification,
)
from medusa.biology.integrated.registry import ensure_model_versions, model_catalog
from medusa.biology.persistence import (
    append_run, get_run, run_to_dict, semantic_link_manifest_digest,
)
from medusa.database import get_session
from medusa.domain.models import (
    BiologicalModuleRun, BiologicalRunLink, Dataset, EvidenceClaim, Measurement,
    VariableDefinition,
)
from medusa.security import Actor, require_roles

router = APIRouter(prefix="/biology", tags=["integrated-biological-models"])


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ContextIn(StrictModel):
    species: str = Field(min_length=1, max_length=120)
    tissue: str = Field(min_length=1, max_length=160)
    cell_type: str = Field(default="unspecified", min_length=1, max_length=160)
    model_system: str = Field(default="unspecified", min_length=1, max_length=160)
    condition: str = Field(default="synthetic_scenario", min_length=1, max_length=200)


class CoupledInitialIn(StrictModel):
    healthy_pool: float = Field(default=1.0, ge=0, le=1_000_000)
    damaged_pool: float = Field(default=0.15, ge=0, le=1_000_000)
    fragmentation_proxy: float = Field(default=0.35, ge=0, le=1)
    energy_capacity: float = Field(default=0.8, ge=0, le=1)
    precursor_pressure: float = Field(default=0.1, ge=0, le=1)
    import_competence: float = Field(default=0.9, ge=0, le=1)
    proteotoxic_burden: float = Field(default=0.1, ge=0, le=1)
    isr_activity: float = Field(default=0.1, ge=0, le=1)
    mtupr_program: float = Field(default=0.1, ge=0, le=1)
    proteostasis_capacity: float = Field(default=0.65, ge=0, le=1)
    translation_brake: float = Field(default=0.05, ge=0, le=1)
    mitophagy_engagement: float = Field(default=0.1, ge=0, le=1)


class CoupledInputsIn(StrictModel):
    environmental_stress: float = Field(default=0.2, ge=0, le=1)
    precursor_load: float = Field(default=0.2, ge=0, le=1)
    protein_synthesis_load: float = Field(default=0.25, ge=0, le=1)


class CoupledParametersIn(StrictModel):
    biogenesis_rate: float = Field(default=0.12, ge=0, le=5)
    damage_rate: float = Field(default=0.08, ge=0, le=5)
    repair_rate: float = Field(default=0.05, ge=0, le=5)
    mitophagy_rate: float = Field(default=0.06, ge=0, le=5)
    fission_rate: float = Field(default=0.10, ge=0, le=5)
    fusion_rate: float = Field(default=0.08, ge=0, le=5)
    energy_recovery_rate: float = Field(default=0.20, ge=0, le=5)
    energy_damage_sensitivity: float = Field(default=0.15, ge=0, le=5)
    precursor_clearance_rate: float = Field(default=0.15, ge=0, le=5)
    import_recovery_rate: float = Field(default=0.12, ge=0, le=5)
    import_impairment_rate: float = Field(default=0.20, ge=0, le=5)
    burden_generation_rate: float = Field(default=0.25, ge=0, le=5)
    chaperone_clearance_rate: float = Field(default=0.15, ge=0, le=5)
    degradation_clearance_rate: float = Field(default=0.12, ge=0, le=5)
    isr_activation_rate: float = Field(default=0.30, ge=0, le=5)
    isr_deactivation_rate: float = Field(default=0.15, ge=0, le=5)
    mtupr_activation_rate: float = Field(default=0.25, ge=0, le=5)
    mtupr_deactivation_rate: float = Field(default=0.10, ge=0, le=5)
    proteostasis_induction_rate: float = Field(default=0.20, ge=0, le=5)
    proteostasis_baseline_rate: float = Field(default=0.02, ge=0, le=5)
    proteostasis_decay_rate: float = Field(default=0.05, ge=0, le=5)
    translation_activation_rate: float = Field(default=0.35, ge=0, le=5)
    translation_recovery_rate: float = Field(default=0.12, ge=0, le=5)
    mitophagy_activation_rate: float = Field(default=0.20, ge=0, le=5)
    mitophagy_recovery_rate: float = Field(default=0.08, ge=0, le=5)
    damage_to_import_coupling: float = Field(default=0.30, ge=0, le=5)
    stress_to_isr_coupling: float = Field(default=0.35, ge=0, le=5)
    isr_to_mitophagy_coupling: float = Field(default=0.25, ge=0, le=5)
    upr_to_mitophagy_coupling: float = Field(default=0.20, ge=0, le=5)


class EvidenceLinkIn(StrictModel):
    claim_id: str = Field(min_length=3, max_length=120)
    relation: str = Field(pattern="^(background|methodological|supports_context|contradicts_context)$")
    rationale: str = Field(min_length=10, max_length=1000)


def _validate_coupled_contract(model: StrictModel) -> None:
    if getattr(model, "duration", None) is not None and model.duration / model.dt > 100_000:
        raise ValueError("duration/dt would exceed 100,000 integration steps")
    if len(set(model.input_measurement_ids)) != len(model.input_measurement_ids):
        raise ValueError("input_measurement_ids cannot contain duplicates")
    if not set(model.measurement_bindings).issubset(set(model.input_measurement_ids)):
        raise ValueError("measurement_bindings keys must be listed in input_measurement_ids")
    allowed_binding_targets = {
        "environmental_stress", "precursor_load", "protein_synthesis_load"
    }
    unknown_targets = sorted(set(model.measurement_bindings.values()) - allowed_binding_targets)
    if unknown_targets:
        raise ValueError(f"unsupported measurement binding target(s): {', '.join(unknown_targets)}")
    if len(set(model.measurement_bindings.values())) != len(model.measurement_bindings):
        raise ValueError("each simulation input can have at most one measurement binding")
    claim_ids = [item.claim_id for item in model.evidence_links]
    if len(set(claim_ids)) != len(claim_ids):
        raise ValueError("evidence_links cannot contain duplicate claim_id values")
    if len(set(model.output_variable_codes.values())) != len(model.output_variable_codes):
        raise ValueError("one Data Core variable cannot be assigned to multiple output states")
    unknown = sorted(set(model.output_variable_codes) - set(OUTPUT_UNITS))
    if unknown:
        raise ValueError(f"unknown output state(s): {', '.join(unknown)}")


class CoupledRunIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.01, gt=0, le=0.05)
    max_output_points: int = Field(default=501, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_run_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        return self


class AttenuationModifiersIn(StrictModel):
    stress_to_isr_scale: float = Field(default=1.0, ge=0.0, le=1.0)
    isr_activation_scale: float = Field(default=1.0, ge=0.0, le=1.0)
    mtupr_activation_scale: float = Field(default=1.0, ge=0.0, le=1.0)
    damage_to_import_scale: float = Field(default=1.0, ge=0.0, le=1.0)


class CoupledPerturbationProbeIn(StrictModel):
    baseline_run_id: str | None = Field(default=None, min_length=3, max_length=120)
    perturbed_run_id: str | None = Field(default=None, min_length=3, max_length=120)
    perturbation_label: str = Field(default="candidate_pathway_attenuation", min_length=2, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    modifiers: AttenuationModifiersIn = Field(default_factory=AttenuationModifiersIn)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.01, gt=0, le=0.05)
    max_output_points: int = Field(default=501, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_probe_contract(self):
        if self.baseline_run_id and not self.baseline_run_id.startswith("BIO-"):
            raise ValueError("baseline_run_id must use the BIO- prefix")
        if self.perturbed_run_id and not self.perturbed_run_id.startswith("BIO-"):
            raise ValueError("perturbed_run_id must use the BIO- prefix")
        if self.baseline_run_id and self.perturbed_run_id and self.baseline_run_id == self.perturbed_run_id:
            raise ValueError("baseline_run_id and perturbed_run_id must be distinct")
        _validate_coupled_contract(self)
        return self


class PerturbationScenarioIn(StrictModel):
    label: str = Field(min_length=1, max_length=120)
    modifiers: AttenuationModifiersIn = Field(default_factory=AttenuationModifiersIn)


class CoupledIdentifiabilityAuditIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    perturbation_scenarios: list[PerturbationScenarioIn] = Field(default_factory=list, max_length=8)
    parameter_names: list[str] | None = Field(default=None, min_length=1, max_length=29)
    sample_fractions: list[float] | None = Field(default=None, min_length=1, max_length=10)
    compare_layers: bool = True
    observation_layer: str | None = Field(default=None, max_length=80)
    observables: list[str] | None = Field(default=None, min_length=1, max_length=14)
    rank_rtol: float = Field(default=1e-4, ge=1e-8, le=1e-1)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.01, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_identifiability_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        validate_parameter_names(self.parameter_names)
        validate_sample_fractions(self.sample_fractions)
        labels = [item.label for item in self.perturbation_scenarios]
        if len(set(labels)) != len(labels):
            raise ValueError("perturbation_scenarios labels must be unique")
        if not self.compare_layers or self.observation_layer is not None or self.observables is not None:
            resolve_observables(observation_layer=self.observation_layer, observables=self.observables)
        return self


class CoupledSensitivityEnvelopeIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    perturbation_label: str = Field(default="candidate_pathway_attenuation", min_length=2, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    modifiers: AttenuationModifiersIn = Field(default_factory=AttenuationModifiersIn)
    relative_spread: float = Field(default=0.20, gt=0.0, le=0.75)
    sample_count: int = Field(default=24, ge=4, le=200)
    seed: int = Field(default=2026, ge=0, le=2**32 - 1)
    target_parameters: list[str] | None = Field(default=None, min_length=1, max_length=29)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.01, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_envelope_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        validate_parameter_names(self.target_parameters)
        return self


class CoupledPracticalIdentifiabilityIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    perturbation_scenarios: list[PerturbationScenarioIn] = Field(default_factory=list, max_length=8)
    target_parameters: list[str] | None = Field(default=None, min_length=1, max_length=29)
    nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=29)
    sample_fractions: list[float] | None = Field(default=None, min_length=1, max_length=10)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    seed: int = Field(default=2026, ge=0, le=2**32 - 1)
    relative_span: float = Field(default=0.50, ge=0.05, le=0.95)
    grid_points: int = Field(default=7, ge=5, le=25)
    max_nfev: int = Field(default=45, ge=20, le=300)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_practical_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        validate_parameter_names(self.target_parameters)
        validate_parameter_names(self.nuisance_parameters)
        validate_sample_fractions(self.sample_fractions)
        if self.grid_points % 2 == 0:
            raise ValueError("grid_points must be an odd integer")
        labels = [item.label for item in self.perturbation_scenarios]
        if len(set(labels)) != len(labels):
            raise ValueError("perturbation_scenarios labels must be unique")
        return self


class CoupledAssayRankingIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    base_layer: str = Field(default="transcript_proxies_only", max_length=80)
    perturbation_scenarios: list[PerturbationScenarioIn] = Field(default_factory=list, max_length=8)
    parameter_names: list[str] | None = Field(default=None, min_length=1, max_length=29)
    sample_fractions: list[float] | None = Field(default=None, min_length=1, max_length=10)
    rank_rtol: float = Field(default=1e-4, ge=1e-8, le=1e-1)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.01, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_assay_ranking_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        resolve_observables(observation_layer=self.base_layer)
        validate_parameter_names(self.parameter_names)
        validate_sample_fractions(self.sample_fractions)
        labels = [item.label for item in self.perturbation_scenarios]
        if len(set(labels)) != len(labels):
            raise ValueError("perturbation_scenarios labels must be unique")
        return self


class CoupledDesignOptimizationIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    perturbation_scenarios: list[PerturbationScenarioIn] = Field(default_factory=list, max_length=8)
    target_parameters: list[str] | None = Field(default=None, min_length=1, max_length=29)
    nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=29)
    baseline_stress_levels: list[float] | None = Field(default=None, min_length=1, max_length=6)
    optimized_stress_levels: list[float] | None = Field(default=None, min_length=1, max_length=6)
    baseline_sample_fractions: list[float] | None = Field(default=None, min_length=1, max_length=10)
    optimized_sample_fractions: list[float] | None = Field(default=None, min_length=1, max_length=10)
    schedule_base_layer: str = Field(default="transcript_proxies_only", max_length=80)
    schedule_parameter_names: list[str] | None = Field(default=None, min_length=1, max_length=29)
    schedule_max_steps: int | None = Field(default=None, ge=1, le=6)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    seed: int = Field(default=2026, ge=0, le=2**32 - 1)
    relative_span: float = Field(default=0.65, ge=0.05, le=0.95)
    grid_points: int = Field(default=7, ge=5, le=25)
    max_nfev: int = Field(default=30, ge=20, le=300)
    rank_rtol: float = Field(default=1e-4, ge=1e-8, le=1e-1)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_design_optimization_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        validate_parameter_names(self.target_parameters)
        validate_parameter_names(self.nuisance_parameters)
        validate_parameter_names(self.schedule_parameter_names)
        validate_sample_fractions(self.baseline_sample_fractions)
        validate_sample_fractions(self.optimized_sample_fractions)
        validate_stress_levels(
            self.baseline_stress_levels, default=(round(float(self.inputs.environmental_stress), 6),)
        )
        validate_stress_levels(self.optimized_stress_levels, default=DEFAULT_OPTIMIZED_STRESS_LEVELS)
        resolve_observables(observation_layer=self.schedule_base_layer)
        if self.grid_points % 2 == 0:
            raise ValueError("grid_points must be an odd integer")
        labels = [item.label for item in self.perturbation_scenarios]
        if len(set(labels)) != len(labels):
            raise ValueError("perturbation_scenarios labels must be unique")
        return self


class CoupledNoiseSweepIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    perturbation_scenarios: list[PerturbationScenarioIn] = Field(default_factory=list, max_length=8)
    target_parameters: list[str] | None = Field(default=None, min_length=1, max_length=29)
    nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=29)
    stress_levels: list[float] | None = Field(default=None, min_length=1, max_length=6)
    sample_fractions: list[float] | None = Field(default=None, min_length=1, max_length=10)
    noise_sd_levels: list[float] | None = Field(default=None, min_length=2, max_length=10)
    seed: int = Field(default=2026, ge=0, le=2**32 - 1)
    relative_span: float = Field(default=0.65, ge=0.05, le=0.95)
    grid_points: int = Field(default=7, ge=5, le=25)
    max_nfev: int = Field(default=30, ge=20, le=300)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_noise_sweep_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        validate_parameter_names(self.target_parameters)
        validate_parameter_names(self.nuisance_parameters)
        validate_stress_levels(self.stress_levels, default=DEFAULT_OPTIMIZED_STRESS_LEVELS)
        validate_sample_fractions(self.sample_fractions)
        validate_noise_sd_levels(self.noise_sd_levels)
        if self.grid_points % 2 == 0:
            raise ValueError("grid_points must be an odd integer")
        labels = [item.label for item in self.perturbation_scenarios]
        if len(set(labels)) != len(labels):
            raise ValueError("perturbation_scenarios labels must be unique")
        return self


class PerturbationModeIn(StrictModel):
    label: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    modifiers: AttenuationModifiersIn = Field(default_factory=AttenuationModifiersIn)
    initial_overrides: dict[str, float] = Field(default_factory=dict, max_length=12)


class CoupledMinimalBudgetIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    base_layer: str = Field(default="transcript_proxies_only", max_length=80)
    perturbation_scenarios: list[PerturbationScenarioIn] = Field(default_factory=list, max_length=8)
    target_parameters: list[str] | None = Field(default=None, min_length=1, max_length=29)
    nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=29)
    stress_levels: list[float] | None = Field(default=None, min_length=1, max_length=6)
    candidate_assay_ids: list[str] | None = Field(default=None, min_length=1, max_length=6)
    timepoint_schedules: list[list[float]] | None = Field(default=None, min_length=1, max_length=6)
    evaluate_k1_profiles: bool = True
    max_pair_profiles: int = Field(default=2, ge=1, le=10)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    seed: int = Field(default=2026, ge=0, le=2**32 - 1)
    relative_span: float = Field(default=0.65, ge=0.05, le=0.95)
    grid_points: int = Field(default=7, ge=5, le=25)
    max_nfev: int = Field(default=30, ge=20, le=300)
    rank_rtol: float = Field(default=1e-4, ge=1e-8, le=1e-1)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_minimal_budget_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        resolve_observables(observation_layer=self.base_layer)
        validate_parameter_names(self.target_parameters)
        validate_parameter_names(self.nuisance_parameters)
        validate_stress_levels(self.stress_levels, default=DEFAULT_OPTIMIZED_STRESS_LEVELS)
        if self.grid_points % 2 == 0:
            raise ValueError("grid_points must be an odd integer")
        labels = [item.label for item in self.perturbation_scenarios]
        if len(set(labels)) != len(labels):
            raise ValueError("perturbation_scenarios labels must be unique")
        return self


class CoupledModeDiscriminabilityIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    modes: list[PerturbationModeIn] | None = Field(default=None, min_length=2, max_length=10)
    observation_layers: dict[str, list[str]] | None = Field(default=None, min_length=1, max_length=6)
    stress_levels: list[float] | None = Field(default=None, min_length=1, max_length=6)
    sample_fractions: list[float] | None = Field(default=None, min_length=1, max_length=10)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    snr_separable_threshold: float = Field(default=3.0, ge=1.0, le=20.0)
    duration: float = Field(default=10.0, gt=0, le=3650)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_mode_discriminability_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        validate_stress_levels(self.stress_levels, default=DEFAULT_OPTIMIZED_STRESS_LEVELS)
        validate_sample_fractions(self.sample_fractions)
        if self.modes is not None:
            labels = [item.label for item in self.modes]
            if len(set(labels)) != len(labels):
                raise ValueError("modes labels must be unique")
        return self


class CoupledJointFrontierIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    design_ids: list[str] | None = Field(default=None, min_length=1, max_length=6)
    sample_fractions: list[float] | None = Field(default=None, min_length=1, max_length=8)
    nominal_oma1_efficacy: float = Field(default=0.52, ge=0.05, le=0.99)
    nominal_dele1_basal_shift: float = Field(default=0.26, ge=0.0, le=0.85)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    rel_se_threshold: float = Field(default=0.25, ge=0.05, le=2.0)
    run_nonlinear_profiles: bool = True
    profile_design_ids: list[str] | None = Field(default=None, min_length=1, max_length=3)
    profile_target_parameters: list[str] | None = Field(default=None, min_length=1, max_length=8)
    relative_span: float = Field(default=0.50, ge=0.05, le=0.95)
    grid_points: int = Field(default=5, ge=5, le=25)
    max_nfev: int = Field(default=20, ge=20, le=300)
    seed: int = Field(default=17, ge=0, le=1_000_000)
    duration: float = Field(default=5.0, gt=0, le=3650)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_joint_frontier_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        if self.grid_points % 2 == 0:
            raise ValueError("grid_points must be an odd integer")
        validate_sample_fractions(
            list(DEFAULT_FRONTIER_SAMPLE_FRACTIONS if self.sample_fractions is None else self.sample_fractions)
        )
        if self.profile_target_parameters is not None:
            validate_parameter_names(self.profile_target_parameters)
        return self


class CoupledHypothesisDiscriminationIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    design_ids: list[str] | None = Field(default=None, min_length=1, max_length=6)
    kinetic_nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=11)
    sample_fractions: list[float] | None = Field(default=None, min_length=1, max_length=8)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    mc_seeds: list[int] | None = Field(default=None, max_length=10)
    max_nfev: int = Field(default=20, ge=10, le=100)
    duration: float = Field(default=5.0, gt=0, le=3650)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=201, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_hypothesis_discrimination_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        validate_sample_fractions(
            list(DEFAULT_FRONTIER_SAMPLE_FRACTIONS if self.sample_fractions is None else self.sample_fractions)
        )
        if self.kinetic_nuisance_parameters is not None:
            validate_parameter_names(self.kinetic_nuisance_parameters)
        return self


class CoupledWashoutFrontierIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    schedule_ids: list[str] | None = Field(default=None, min_length=1, max_length=6)
    assay_ids: list[str] | None = Field(default=None, min_length=1, max_length=5)
    nominal_oma1_efficacy: float = Field(default=0.52, ge=0.05, le=0.99)
    nominal_dele1_basal_shift: float = Field(default=0.26, ge=0.0, le=0.85)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    rel_se_threshold: float = Field(default=0.25, ge=0.05, le=2.0)
    run_nonlinear_profiles: bool = True
    profile_schedule_ids: list[str] | None = Field(default=None, min_length=1, max_length=4)
    profile_target_parameters: list[str] | None = Field(default=None, min_length=1, max_length=6)
    profile_nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=8)
    relative_span: float = Field(default=0.50, ge=0.05, le=0.95)
    grid_points: int = Field(default=5, ge=5, le=25)
    max_nfev: int = Field(default=20, ge=20, le=300)
    seed: int = Field(default=17, ge=0, le=1_000_000)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=301, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_washout_frontier_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        if 15.0 / self.dt > 100_000:
            raise ValueError("schedule duration/dt would exceed 100,000 integration steps")
        _validate_coupled_contract(self)
        if self.grid_points % 2 == 0:
            raise ValueError("grid_points must be an odd integer")
        if self.profile_target_parameters is not None:
            validate_parameter_names(self.profile_target_parameters)
        if self.profile_nuisance_parameters is not None:
            validate_parameter_names(self.profile_nuisance_parameters)
        return self


class CoupledWashoutDiscriminationIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    schedule_ids: list[str] | None = Field(default=None, min_length=1, max_length=6)
    assay_ids: list[str] | None = Field(default=None, min_length=1, max_length=5)
    kinetic_nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=11)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    mc_seeds: list[int] | None = Field(default=None, max_length=10)
    max_nfev: int = Field(default=20, ge=10, le=100)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=301, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_washout_discrimination_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        if 15.0 / self.dt > 100_000:
            raise ValueError("schedule duration/dt would exceed 100,000 integration steps")
        _validate_coupled_contract(self)
        if self.kinetic_nuisance_parameters is not None:
            validate_parameter_names(self.kinetic_nuisance_parameters)
        return self


class CoupledCompactWashoutParetoIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    analyzed_parameters: list[str] | None = Field(default=None, min_length=1, max_length=11)
    assay_ids: list[str] | None = Field(default=None, min_length=1, max_length=4)
    schedule_ids: list[str] | None = Field(default=None, min_length=1, max_length=5)
    nominal_oma1_efficacy: float = Field(default=0.25, ge=0.05, le=0.99)
    nominal_dele1_basal_shift: float = Field(default=0.25, ge=0.0, le=0.85)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    rel_se_threshold: float = Field(default=0.35, ge=0.05, le=2.0)
    kinetic_nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=11)
    max_nfev: int = Field(default=12, ge=8, le=100)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=301, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_compact_washout_pareto_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        if 15.0 / self.dt > 100_000:
            raise ValueError("duration / dt cannot exceed 100,000 integration steps")
        if self.analyzed_parameters is not None:
            validate_parameter_names(self.analyzed_parameters)
        if self.kinetic_nuisance_parameters is not None:
            validate_parameter_names(self.kinetic_nuisance_parameters)
        return self


class CoupledHeteroscedasticWashoutGlsIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    arm_variance_ratios: dict[str, float] | None = None
    analyzed_parameters: list[str] | None = Field(default=None, min_length=1, max_length=11)
    assay_ids: list[str] | None = Field(default=None, min_length=1, max_length=4)
    stress_levels: list[float] | None = Field(default=None, min_length=1, max_length=6)
    pulse_duration: float = Field(default=3.0, gt=0.0, le=365.0)
    washout_duration: float = Field(default=12.0, gt=0.0, le=3650.0)
    sample_times: list[float] | None = Field(default=None, min_length=2, max_length=12)
    nominal_oma1_efficacy: float = Field(default=0.25, ge=0.05, le=0.99)
    nominal_dele1_basal_shift: float = Field(default=0.25, ge=0.0, le=0.85)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    rel_se_threshold: float = Field(default=0.35, ge=0.05, le=2.0)
    min_arm_replicate_fraction: float = Field(default=0.30, ge=0.10, le=0.80)
    kinetic_nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=11)
    max_nfev: int = Field(default=12, ge=8, le=100)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=301, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_heteroscedastic_washout_gls_contract(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        if (self.pulse_duration + self.washout_duration) / self.dt > 100_000:
            raise ValueError("(pulse_duration + washout_duration) / dt cannot exceed 100,000 integration steps")
        if self.stress_levels is not None:
            validate_stress_levels(self.stress_levels, default=(0.0, 0.8))
        if self.analyzed_parameters is not None:
            validate_parameter_names(self.analyzed_parameters)
        if self.kinetic_nuisance_parameters is not None:
            validate_parameter_names(self.kinetic_nuisance_parameters)
        return self


class CornerRegimeIn(StrictModel):
    regime_id: str = Field(min_length=2, max_length=80)
    oma1_efficacy_scale: float = Field(ge=0.05, le=0.95)
    dele1_basal_state_shift: float = Field(ge=0.05, le=0.95)


class TemporalCandidateScheduleIn(StrictModel):
    schedule_id: str = Field(min_length=2, max_length=80)
    pulse_duration: float = Field(gt=0.0, le=365.0)
    sample_times: list[float] = Field(min_length=2, max_length=8)


class _BaseCovarianceWashoutIn(StrictModel):
    run_id: str | None = Field(default=None, min_length=3, max_length=120)
    data_scope: str = Field(default="synthetic_only", pattern="^synthetic_only$")
    context: ContextIn
    initial: CoupledInitialIn = Field(default_factory=CoupledInitialIn)
    inputs: CoupledInputsIn = Field(default_factory=CoupledInputsIn)
    parameters: CoupledParametersIn = Field(default_factory=CoupledParametersIn)
    arm_variance_ratios: dict[str, float] | None = None
    analyzed_parameters: list[str] | None = Field(default=None, min_length=1, max_length=11)
    assay_ids: list[str] | None = Field(default=None, min_length=1, max_length=4)
    stress_levels: list[float] | None = Field(default=None, min_length=1, max_length=6)
    pulse_duration: float = Field(default=3.0, gt=0.0, le=365.0)
    washout_duration: float = Field(default=12.0, ge=0.0, le=3650.0)
    sample_times: list[float] | None = Field(default=None, min_length=2, max_length=8)
    rho_ctrl: float = Field(default=0.46, gt=-0.25, lt=0.95)
    rho_rep: float = Field(default=0.35, ge=0.0, lt=0.95)
    noise_sd: float = Field(default=0.015, ge=0.001, le=0.25)
    rel_se_threshold: float = Field(default=0.35, ge=0.05, le=2.0)
    kinetic_nuisance_parameters: list[str] | None = Field(default=None, min_length=1, max_length=11)
    max_nfev: int = Field(default=14, ge=6, le=100)
    dt: float = Field(default=0.05, gt=0, le=0.05)
    max_output_points: int = Field(default=301, ge=2, le=5000)
    output_variable_codes: dict[str, str] = Field(default_factory=dict, max_length=12)
    input_measurement_ids: list[str] = Field(default_factory=list, max_length=100)
    measurement_bindings: dict[str, str] = Field(default_factory=dict, max_length=100)
    evidence_links: list[EvidenceLinkIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _validate_base_cov_washout(self):
        if self.run_id and not self.run_id.startswith("BIO-"):
            raise ValueError("run_id must use the BIO- prefix")
        _validate_coupled_contract(self)
        if (self.pulse_duration + self.washout_duration) / self.dt > 100_000:
            raise ValueError("(pulse_duration + washout_duration) / dt cannot exceed 100,000 integration steps")
        if self.stress_levels is not None:
            validate_stress_levels(self.stress_levels, default=(0.0, 0.8))
        if self.analyzed_parameters is not None:
            validate_parameter_names(self.analyzed_parameters)
        if self.kinetic_nuisance_parameters is not None:
            validate_parameter_names(self.kinetic_nuisance_parameters)
        return self


class CoupledCovarianceAwareGlsDesignIn(_BaseCovarianceWashoutIn):
    nominal_oma1_efficacy: float = Field(default=0.25, ge=0.05, le=0.95)
    nominal_dele1_basal_shift: float = Field(default=0.25, ge=0.0, le=0.95)
    min_arm_replicate_fraction: float = Field(default=0.40, ge=0.20, le=0.90)
    optimize_temporal_schedule: bool = True
    candidate_schedules: list[TemporalCandidateScheduleIn] | None = Field(default=None, min_length=1, max_length=10)


class CoupledIntegerRobustWashoutIn(_BaseCovarianceWashoutIn):
    replicate_budgets: list[int] = Field(default_factory=lambda: [8, 10, 12, 16], min_length=1, max_length=8)
    reference_replicates_per_arm: float = Field(default=3.0, ge=1.0, le=12.0)
    min_replicates_per_arm: int = Field(default=1, ge=1, le=4)
    corner_regimes: list[CornerRegimeIn] | None = Field(default=None, min_length=1, max_length=9)
    conservative_h3_basal_shift: float = Field(default=0.22, ge=0.14, le=0.45)


class McDesignStrategyIn(StrictModel):
    strategy_id: str = Field(min_length=2, max_length=80)
    allocation: dict[str, int] = Field(min_length=4, max_length=4)
    pulse_duration: float | None = Field(default=None, gt=0.0, le=365.0)
    sample_times: list[float] | None = Field(default=None, min_length=2, max_length=8)


class CoupledMcDesignVerificationIn(_BaseCovarianceWashoutIn):
    pulse_duration: float = Field(default=2.0, gt=0.0, le=365.0)
    rel_se_threshold: float = Field(default=0.50, ge=0.05, le=2.0)
    reference_replicates_per_arm: float = Field(default=3.0, ge=1.0, le=12.0)
    strategies: list[McDesignStrategyIn] | None = Field(default=None, min_length=1, max_length=8)
    n_mc_replicates: int = Field(default=8, ge=2, le=40)
    mc_seed: int = Field(default=1501, ge=0, le=2**31 - 1)
    max_nfev: int = Field(default=20, ge=6, le=100)
    h3_basal_shift_truth: float = Field(default=0.24, ge=0.14, le=0.45)


def _context_dict(context: ContextIn) -> dict:
    return context.model_dump(mode="json")


def _context_match(claim: EvidenceClaim, context: ContextIn) -> str:
    species = (claim.species or "").strip().casefold()
    target_species = context.species.strip().casefold()
    tissue = (claim.tissue_or_context or "").strip().casefold()
    target_tissue = context.tissue.strip().casefold()
    explicit_mismatch = bool(species and species not in {"unspecified", "not_specified"} and species != target_species)
    if tissue and target_tissue not in {"unspecified", "not specified"}:
        tissue_mismatch = target_tissue not in tissue and tissue not in target_tissue
    else:
        tissue_mismatch = False
    if explicit_mismatch or tissue_mismatch:
        return "mismatch"
    if not species or not tissue or target_tissue in {"unspecified", "not specified"}:
        return "partial"
    return "match"


def _prepare_links(
    db: Session, payload: CoupledRunIn, *, actor_id: str
) -> tuple[list[dict], list[str], dict[str, float]]:
    links: list[dict] = []
    warnings: list[str] = []
    effective_inputs = payload.inputs.model_dump()
    model_ids = ensure_model_versions(db, actor_id=actor_id)
    for model_id in model_ids:
        links.append({
            "link_id": f"BL-{uuid4().hex[:20]}",
            "link_kind": "model_component",
            "model_version_id": model_id,
            "relation": "coupled_component" if "COUPLED" not in model_id else "primary_model",
            "link_context_json": {"model_status": "experimental", "source_digest_registered": True},
            "note": "Versioned model registration; not evidence of biological validity.",
        })

    for output_name, variable_code in payload.output_variable_codes.items():
        variable = db.get(VariableDefinition, variable_code)
        if variable is None:
            raise HTTPException(422, f"Unknown Data Core variable_code: {variable_code}")
        allowed = set(variable.allowed_units or []) | {variable.canonical_unit}
        required_unit = OUTPUT_UNITS[output_name]
        if required_unit not in allowed and not (required_unit == "a.u." and "arbitrary_unit" in allowed):
            raise HTTPException(
                422,
                f"Variable {variable_code} does not allow the model output unit {required_unit}",
            )
        links.append({
            "link_id": f"BL-{uuid4().hex[:20]}",
            "link_kind": "output_variable",
            "variable_code": variable_code,
            "relation": "simulated_output_proxy",
            "link_context_json": {"output_state": output_name, "unit": required_unit,
                                  "context": _context_dict(payload.context),
                                  "provenance": "simulated"},
            "note": "Links a model output proxy to a Data Core variable definition; no Measurement row is created.",
        })

    for measurement_id in payload.input_measurement_ids:
        measurement = db.get(Measurement, measurement_id)
        if measurement is None:
            raise HTTPException(422, f"Unknown input measurement_id: {measurement_id}")
        dataset = db.get(Dataset, measurement.dataset_id)
        if dataset is None or dataset.source_type != "synthetic" or dataset.access_status != "approved":
            raise HTTPException(403, "Integrated biological models accept links to approved synthetic datasets only")
        if measurement.quality_status != "valid" or measurement.provenance not in {"observed", "derived"}:
            raise HTTPException(422, "Input measurements must be valid observed/derived records in a synthetic dataset")
        target = payload.measurement_bindings.get(measurement_id)
        if target:
            if measurement.unit not in {"a.u.", "arbitrary_unit"}:
                raise HTTPException(
                    422,
                    f"Measurement {measurement_id} must use a.u. or arbitrary_unit for normalized model input binding",
                )
            value = float(measurement.value)
            if not 0.0 <= value <= 1.0:
                raise HTTPException(
                    422,
                    f"Measurement {measurement_id} value must be within [0, 1] for {target}",
                )
            effective_inputs[target] = value
            relation = "applied_synthetic_input"
            note = (
                f"Synthetic measurement explicitly applied to model input '{target}' after unit/range checks; "
                "not a real biological observation."
            )
        else:
            value = float(measurement.value)
            relation = "synthetic_context_reference"
            note = (
                "Synthetic measurement linked for provenance/context only; it is not consumed by the equations "
                "unless explicitly mapped in measurement_bindings."
            )
        links.append({
            "link_id": f"BL-{uuid4().hex[:20]}",
            "link_kind": "input_measurement",
            "measurement_id": measurement_id,
            "relation": relation,
            "link_context_json": {"dataset_id": dataset.dataset_id, "source_type": dataset.source_type,
                                  "quality_status": measurement.quality_status,
                                  "provenance": measurement.provenance,
                                  "variable_code": measurement.variable_code,
                                  "unit": measurement.unit, "value": value,
                                  "applied_to_model_input": target},
            "note": note,
        })

    for item in payload.evidence_links:
        claim = db.get(EvidenceClaim, item.claim_id)
        if claim is None:
            raise HTTPException(422, f"Unknown evidence claim_id: {item.claim_id}")
        match = _context_match(claim, payload.context)
        if match == "mismatch":
            warnings.append(f"evidence_context_mismatch:{claim.claim_id}")
        elif match == "partial":
            warnings.append(f"evidence_context_partially_specified:{claim.claim_id}")
        if item.relation == "supports_context" and match != "match":
            warnings.append(f"support_relation_requires_context_review:{claim.claim_id}")
        if item.relation == "supports_context" and claim.claim_status != "curated":
            warnings.append(f"support_relation_claim_not_curated:{claim.claim_id}")
        links.append({
            "link_id": f"BL-{uuid4().hex[:20]}",
            "link_kind": "evidence_context",
            "claim_id": claim.claim_id,
            "relation": item.relation,
            "link_context_json": {"claim_status": claim.claim_status,
                                  "evidence_level": claim.evidence_level,
                                  "claim_type": claim.claim_type,
                                  "species": claim.species,
                                  "tissue_or_context": claim.tissue_or_context,
                                  "context_match": match,
                                  "source_id": claim.source_id},
            "note": item.rationale,
        })
    return links, warnings, effective_inputs


@router.get("/integrated-models")
def list_integrated_models(actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin"))):
    return {
        "integration_release": "4.93.0-RI2",
        "milestone_extension": "4.95.0-RI6",
        "latest_extension": "4.104.0-RI15",
        "supports_perturbation_probe": True,
        "supports_identifiability_audit": True,
        "supports_sensitivity_envelope": True,
        "supports_practical_identifiability": True,
        "supports_assay_design_ranking": True,
        "supports_design_optimization": True,
        "supports_noise_breakdown_sweep": True,
        "supports_minimal_assay_budget": True,
        "supports_perturbation_mode_discriminability": True,
        "supports_joint_nuisance_frontier": True,
        "supports_hypothesis_discrimination": True,
        "supports_washout_recovery_frontier": True,
        "supports_washout_hypothesis_discrimination": True,
        "supports_compact_washout_pareto": True,
        "supports_heteroscedastic_washout_gls": True,
        "supports_covariance_aware_gls_design": True,
        "supports_integer_robust_washout_design": True,
        "supports_correlated_mc_design_verification": True,
        "observation_layers": {k: list(v) for k, v in OBSERVATION_LAYERS.items()},
        "candidate_lab_assays": {
            key: {
                "observables": list(spec["observables"]),
                "linked_medusa_modules": list(spec["linked_medusa_modules"]),
                "description": spec["description"],
            }
            for key, spec in CANDIDATE_LAB_ASSAYS.items()
        },
        "core_version": "4.63.0",
        "models": model_catalog(),
        "data_scope": "synthetic_only",
        "clinical_use_authorized": False,
        "source_note": "RI2 is a specification-led reimplementation; the earlier V5 source ZIPs were not available for a literal source-code port.",
    }


@router.post("/models/coupled-mqc-mtupr/simulate", status_code=201)
def simulate_coupled_model(
    payload: CoupledRunIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    if payload.run_id and db.get(BiologicalModuleRun, payload.run_id):
        raise HTTPException(409, "biology run_id already exists")
    try:
        initial = CoupledInitialState(**payload.initial.model_dump())
        params = CoupledParameters(**payload.parameters.model_dump())
        inputs = CoupledInputs(**payload.inputs.model_dump())
        links, link_warnings, effective_inputs = _prepare_links(
            db, payload, actor_id=actor.username
        )
        effective_inputs_model = CoupledInputs(**effective_inputs)
        result = simulate_coupled(
            initial, params, effective_inputs_model, duration=payload.duration, dt=payload.dt,
            max_output_points=payload.max_output_points,
        )
    except HTTPException:
        raise
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc

    result["linked_output_variables"] = payload.output_variable_codes
    result["linked_measurement_reference_ids"] = payload.input_measurement_ids
    result["measurement_bindings_applied"] = payload.measurement_bindings
    result["effective_inputs"] = effective_inputs
    result["linked_evidence_claim_ids"] = [item.claim_id for item in payload.evidence_links]
    result["linkage_warnings"] = link_warnings
    result["scientific_scope"] = {
        "species_context": payload.context.species,
        "tissue_context": payload.context.tissue,
        "condition": payload.context.condition,
        "model_status": "experimental",
        "evidence_links_are_not_automatic_support": True,
        "simulated_outputs_are_not_measurements": True,
    }
    input_payload = payload.model_dump(mode="json")
    try:
        row = append_run(
            db,
            module_code="coupled_mqc_mtupr_isr",
            module_version="1.0.0",
            input_payload=input_payload,
            result_payload=result,
            actor_id=actor.username,
            request_id=x_request_id[:160] if x_request_id else None,
            run_id=payload.run_id,
            integration_release="4.93.0-RI2",
            extra_provenance={
                "implementation_origin": "specification_led_reimplementation",
                "source_port_status": "literal_v5_source_not_available_in_current_library",
                "model_status": "experimental",
                "equation_engine": "fixed_step_RK4",
                "biological_calibration": "not_performed",
            },
            links=links,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, detail=str(exc)) from exc
    return run_to_dict(row)


@router.get("/runs/{run_id}/lineage")
def get_integrated_run_lineage(
    run_id: str,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("viewer", "researcher", "curator", "admin")),
):
    row = get_run(db, run_id)
    if row is None:
        raise HTTPException(404, "Biology module run not found")
    links = db.scalars(
        select(BiologicalRunLink).where(BiologicalRunLink.run_id == run_id).order_by(BiologicalRunLink.created_at)
    ).all()
    serialized_links = [{
            "link_id": link.link_id,
            "link_kind": link.link_kind,
            "model_version_id": link.model_version_id,
            "variable_code": link.variable_code,
            "measurement_id": link.measurement_id,
            "claim_id": link.claim_id,
            "relation": link.relation,
            "link_context_json": link.link_context_json,
            "note": link.note,
        } for link in links]
    actual_link_digest = semantic_link_manifest_digest(serialized_links)
    expected_link_digest = row.provenance_json.get("linkage_manifest_sha256")
    return {
        "run_id": run_id,
        "run_digest": row.run_digest,
        "digest_valid": run_to_dict(row)["digest_valid"],
        "linkage_manifest_sha256": expected_link_digest,
        "linkage_manifest_valid": actual_link_digest == expected_link_digest,
        "links": [{
            "link_id": link.link_id,
            "link_kind": link.link_kind,
            "model_version_id": link.model_version_id,
            "variable_code": link.variable_code,
            "measurement_id": link.measurement_id,
            "claim_id": link.claim_id,
            "relation": link.relation,
            "context": link.link_context_json,
            "note": link.note,
            "created_by": link.created_by,
            "created_at": link.created_at.replace(tzinfo=timezone.utc).isoformat()
                if link.created_at.tzinfo is None else link.created_at.isoformat(),
        } for link in links],
        "automatic_evidence_adjudication": False,
        "clinical_use_authorized": False,
    }


@router.post("/models/coupled-mqc-mtupr/perturbation-probe", status_code=201)
def run_coupled_perturbation_probe(
    payload: CoupledPerturbationProbeIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    baseline_run_id = payload.baseline_run_id or f"BIO-BASE-{uuid4().hex[:16]}"
    perturbed_run_id = payload.perturbed_run_id or f"BIO-PERT-{uuid4().hex[:16]}"
    if baseline_run_id == perturbed_run_id:
        raise HTTPException(422, "baseline_run_id and perturbed_run_id must be distinct")
    for candidate_id in (baseline_run_id, perturbed_run_id):
        if db.get(BiologicalModuleRun, candidate_id) is not None:
            raise HTTPException(409, f"biology run_id already exists: {candidate_id}")

    baseline_links, warnings, effective_inputs = _prepare_links(db, payload, actor_id=actor.username)
    perturbed_links, _, _ = _prepare_links(db, payload, actor_id=actor.username)

    modifiers = AttenuationModifiers(**payload.modifiers.model_dump())
    probe = simulate_paired_attenuation_probe(
        initial=CoupledInitialState(**payload.initial.model_dump()),
        parameters=CoupledParameters(**payload.parameters.model_dump()),
        inputs=CoupledInputs(**effective_inputs),
        modifiers=modifiers,
        duration=payload.duration,
        dt=payload.dt,
        max_output_points=payload.max_output_points,
    )

    shared_meta = {
        "effective_inputs": effective_inputs,
        "measurement_bindings_applied": dict(payload.measurement_bindings),
        "warnings": warnings,
    }
    base_input_payload = payload.model_dump(mode="json", exclude={"baseline_run_id", "perturbed_run_id"})
    base_row = append_run(
        db,
        run_id=baseline_run_id,
        module_code="coupled_mqc_mtupr_isr",
        module_version="1.0.0",
        input_payload={**base_input_payload, "probe_role": "baseline"},
        result_payload={**probe["baseline_result"], **shared_meta},
        actor_id=actor.username,
        request_id=x_request_id,
        integration_release="4.93.0-RI2",
        extra_provenance={
            "implementation_origin": "specification_led_reimplementation",
            "milestone_extension": "4.95.0-RI6",
            "probe_role": "baseline",
            "perturbation_label": payload.perturbation_label,
            "paired_run_id": perturbed_run_id,
        },
        links=baseline_links,
    )
    pert_row = append_run(
        db,
        run_id=perturbed_run_id,
        module_code="coupled_mqc_mtupr_isr",
        module_version="1.0.0",
        input_payload={
            **base_input_payload,
            "probe_role": "perturbed",
            "effective_parameters": probe["perturbed_parameters"],
        },
        result_payload={**probe["perturbed_result"], **shared_meta},
        actor_id=actor.username,
        request_id=x_request_id,
        integration_release="4.93.0-RI2",
        extra_provenance={
            "implementation_origin": "specification_led_reimplementation",
            "milestone_extension": "4.95.0-RI6",
            "probe_role": "perturbed",
            "perturbation_label": payload.perturbation_label,
            "paired_run_id": baseline_run_id,
            "attenuation_modifiers": probe["attenuation_summary"]["modifiers"],
        },
        links=perturbed_links,
    )
    return {
        "integration_release": "4.95.0-RI6",
        "perturbation_label": payload.perturbation_label,
        "baseline_run_id": base_row.run_id,
        "perturbed_run_id": pert_row.run_id,
        "audit_ready_pair": {
            "baseline_run_id": base_row.run_id,
            "perturbed_run_id": pert_row.run_id,
        },
        "baseline_run": run_to_dict(base_row),
        "perturbed_run": run_to_dict(pert_row),
        "attenuation_summary": probe["attenuation_summary"],
        "warnings": warnings,
        "parameter_calibration_performed": False,
        "biological_validation_claimed": False,
        "clinical_use_authorized": False,
    }


@router.post("/models/coupled-mqc-mtupr/identifiability-audit", status_code=201)
def run_coupled_identifiability_audit(
    payload: CoupledIdentifiabilityAuditIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    if payload.run_id and db.get(BiologicalModuleRun, payload.run_id) is not None:
        raise HTTPException(409, f"biology run_id already exists: {payload.run_id}")
    try:
        links, warnings, effective_inputs = _prepare_links(db, payload, actor_id=actor.username)
        scenarios = (
            tuple((item.label, AttenuationModifiers(**item.modifiers.model_dump())) for item in payload.perturbation_scenarios)
            if payload.perturbation_scenarios
            else DEFAULT_PERTURBATION_SCENARIOS
        )
        initial = CoupledInitialState(**payload.initial.model_dump())
        parameters = CoupledParameters(**payload.parameters.model_dump())
        inputs = CoupledInputs(**effective_inputs)
        if payload.compare_layers:
            audit = compare_observation_identifiability(
                initial=initial,
                parameters=parameters,
                inputs=inputs,
                perturbation_scenarios=scenarios,
                parameter_names=payload.parameter_names,
                sample_fractions=payload.sample_fractions,
                duration=payload.duration,
                dt=payload.dt,
                max_output_points=payload.max_output_points,
                rank_rtol=payload.rank_rtol,
            )
        else:
            observables = resolve_observables(
                observation_layer=payload.observation_layer,
                observables=payload.observables,
            )
            single = analyze_identifiability_design(
                design_id=payload.observation_layer or "custom_observation_design",
                initial=initial,
                parameters=parameters,
                inputs=inputs,
                scenarios=scenarios,
                observables=observables,
                sample_fractions=validate_sample_fractions(payload.sample_fractions),
                parameter_names=validate_parameter_names(payload.parameter_names),
                duration=payload.duration,
                dt=payload.dt,
                max_output_points=payload.max_output_points,
                rank_rtol=payload.rank_rtol,
            )
            audit = {
                "schema": "medusa.biology.coupled_identifiability_audit.v1",
                "designs": {single["design_id"]: single},
                "calibration_gate": {
                    "status": "blocked",
                    "eligible_for_parameter_calibration": False,
                    "reason": "Single-design identifiability diagnostic is exploratory only.",
                },
                "scientific_scope": {
                    "parameter_calibration_performed": False,
                    "biological_validation_claimed": False,
                    "clinical_use_authorized": False,
                    "simulated_outputs_are_not_measurements": True,
                },
            }
    except HTTPException:
        raise
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc

    audit["effective_inputs"] = effective_inputs
    audit["warnings"] = warnings
    row = append_run(
        db,
        run_id=payload.run_id,
        module_code="coupled_mqc_mtupr_isr",
        module_version="1.0.0",
        input_payload=payload.model_dump(mode="json", exclude={"run_id"}),
        result_payload=audit,
        actor_id=actor.username,
        request_id=x_request_id[:160] if x_request_id else None,
        integration_release="4.93.0-RI2",
        extra_provenance={
            "implementation_origin": "specification_led_reimplementation",
            "milestone_extension": "4.96.0-RI7",
            "analysis_kind": "fim_identifiability_audit",
            "compare_layers": payload.compare_layers,
        },
        links=links,
    )
    run_dict = run_to_dict(row)
    return {
        "integration_release": "4.96.0-RI7",
        "run_id": row.run_id,
        "run_digest": row.run_digest,
        "digest_valid": run_dict["digest_valid"],
        "identifiability": audit,
        "warnings": warnings,
        "parameter_calibration_performed": False,
        "biological_validation_claimed": False,
        "clinical_use_authorized": False,
    }


@router.post("/models/coupled-mqc-mtupr/sensitivity-envelope", status_code=201)
def run_coupled_sensitivity_envelope(
    payload: CoupledSensitivityEnvelopeIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    if payload.run_id and db.get(BiologicalModuleRun, payload.run_id) is not None:
        raise HTTPException(409, f"biology run_id already exists: {payload.run_id}")
    try:
        links, warnings, effective_inputs = _prepare_links(db, payload, actor_id=actor.username)
        envelope = evaluate_sensitivity_envelope(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            modifiers=AttenuationModifiers(**payload.modifiers.model_dump()),
            relative_spread=payload.relative_spread,
            sample_count=payload.sample_count,
            seed=payload.seed,
            target_parameters=payload.target_parameters,
            duration=payload.duration,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        )
    except HTTPException:
        raise
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc

    envelope["effective_inputs"] = effective_inputs
    envelope["warnings"] = warnings
    row = append_run(
        db,
        run_id=payload.run_id,
        module_code="coupled_mqc_mtupr_isr",
        module_version="1.0.0",
        input_payload=payload.model_dump(mode="json", exclude={"run_id"}),
        result_payload=envelope,
        actor_id=actor.username,
        request_id=x_request_id[:160] if x_request_id else None,
        integration_release="4.93.0-RI2",
        extra_provenance={
            "implementation_origin": "specification_led_reimplementation",
            "milestone_extension": "4.96.0-RI7",
            "analysis_kind": "perturbation_sensitivity_envelope",
            "perturbation_label": payload.perturbation_label,
        },
        links=links,
    )
    run_dict = run_to_dict(row)
    return {
        "integration_release": "4.96.0-RI7",
        "perturbation_label": payload.perturbation_label,
        "run_id": row.run_id,
        "run_digest": row.run_digest,
        "digest_valid": run_dict["digest_valid"],
        "envelope": envelope,
        "warnings": warnings,
        "parameter_calibration_performed": False,
        "biological_validation_claimed": False,
        "clinical_use_authorized": False,
    }


def _scenarios_from_payload(payload_scenarios: list[PerturbationScenarioIn]):
    return (
        tuple((item.label, AttenuationModifiers(**item.modifiers.model_dump())) for item in payload_scenarios)
        if payload_scenarios
        else DEFAULT_PERTURBATION_SCENARIOS
    )


def _persist_coupled_ri8_diagnostic(
    *,
    db: Session,
    payload: StrictModel,
    actor: Actor,
    x_request_id: str | None,
    analysis_kind: str,
    result_key: str,
    compute_fn,
    milestone_extension: str = "4.97.0-RI8",
) -> dict:
    if payload.run_id and db.get(BiologicalModuleRun, payload.run_id) is not None:
        raise HTTPException(409, f"biology run_id already exists: {payload.run_id}")
    try:
        links, warnings, effective_inputs = _prepare_links(db, payload, actor_id=actor.username)
        report = compute_fn(effective_inputs)
    except HTTPException:
        raise
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc

    report["effective_inputs"] = effective_inputs
    report["warnings"] = warnings
    row = append_run(
        db,
        run_id=payload.run_id,
        module_code="coupled_mqc_mtupr_isr",
        module_version="1.0.0",
        input_payload=payload.model_dump(mode="json", exclude={"run_id"}),
        result_payload=report,
        actor_id=actor.username,
        request_id=x_request_id[:160] if x_request_id else None,
        integration_release="4.93.0-RI2",
        extra_provenance={
            "implementation_origin": "specification_led_reimplementation",
            "milestone_extension": milestone_extension,
            "analysis_kind": analysis_kind,
        },
        links=links,
    )
    run_dict = run_to_dict(row)
    return {
        "integration_release": milestone_extension,
        "run_id": row.run_id,
        "run_digest": row.run_digest,
        "digest_valid": run_dict["digest_valid"],
        result_key: report,
        "warnings": warnings,
        "parameter_calibration_performed": False,
        "biological_validation_claimed": False,
        "clinical_use_authorized": False,
    }


@router.post("/models/coupled-mqc-mtupr/practical-identifiability", status_code=201)
def run_coupled_practical_identifiability(
    payload: CoupledPracticalIdentifiabilityIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    scenarios = _scenarios_from_payload(payload.perturbation_scenarios)
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="profile_likelihood_practical_identifiability",
        result_key="practical_identifiability",
        compute_fn=lambda effective_inputs: compare_practical_identifiability_layers(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            perturbation_scenarios=scenarios,
            target_parameters=payload.target_parameters,
            nuisance_parameters=payload.nuisance_parameters,
            sample_fractions=payload.sample_fractions,
            noise_sd=payload.noise_sd,
            seed=payload.seed,
            relative_span=payload.relative_span,
            grid_points=payload.grid_points,
            duration=payload.duration,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
            max_nfev=payload.max_nfev,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/assay-design-ranking", status_code=201)
def run_coupled_assay_design_ranking(
    payload: CoupledAssayRankingIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    scenarios = _scenarios_from_payload(payload.perturbation_scenarios)
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="assay_design_identifiability_ranking",
        result_key="assay_design_ranking",
        compute_fn=lambda effective_inputs: rank_experimental_assay_designs(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            base_layer=payload.base_layer,
            perturbation_scenarios=scenarios,
            parameter_names=payload.parameter_names,
            sample_fractions=payload.sample_fractions,
            duration=payload.duration,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
            rank_rtol=payload.rank_rtol,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/design-optimization", status_code=201)
def run_coupled_design_optimization(
    payload: CoupledDesignOptimizationIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    scenarios = _scenarios_from_payload(payload.perturbation_scenarios)

    def _compute(effective_inputs: dict) -> dict:
        initial_state = CoupledInitialState(**payload.initial.model_dump())
        params_obj = CoupledParameters(**payload.parameters.model_dump())
        inputs_obj = CoupledInputs(**effective_inputs)
        multi_stress = evaluate_multi_stress_practical_identifiability(
            initial=initial_state,
            parameters=params_obj,
            inputs=inputs_obj,
            perturbation_scenarios=scenarios,
            target_parameters=payload.target_parameters,
            nuisance_parameters=payload.nuisance_parameters,
            baseline_stress_levels=payload.baseline_stress_levels,
            optimized_stress_levels=payload.optimized_stress_levels,
            baseline_sample_fractions=payload.baseline_sample_fractions,
            optimized_sample_fractions=payload.optimized_sample_fractions,
            noise_sd=payload.noise_sd,
            seed=payload.seed,
            relative_span=payload.relative_span,
            grid_points=payload.grid_points,
            duration=payload.duration,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
            max_nfev=payload.max_nfev,
        )
        schedule = optimize_sequential_assay_schedule(
            initial=initial_state,
            parameters=params_obj,
            inputs=inputs_obj,
            base_layer=payload.schedule_base_layer,
            stress_levels=multi_stress["optimized_stress_levels"],
            perturbation_scenarios=scenarios,
            parameter_names=payload.schedule_parameter_names,
            sample_fractions=multi_stress["optimized_sample_fractions"],
            max_steps=payload.schedule_max_steps,
            duration=payload.duration,
            dt=min(payload.dt, 0.02),
            max_output_points=payload.max_output_points,
            rank_rtol=payload.rank_rtol,
        )
        return {
            "schema": "medusa.biology.coupled_design_optimization.v1",
            "multi_stress_practical_identifiability": multi_stress,
            "sequential_assay_schedule": schedule,
            "calibration_gate": multi_stress["calibration_gate"],
            "scientific_scope": multi_stress["scientific_scope"],
        }

    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="multi_dose_design_optimization_and_sequential_schedule",
        result_key="design_optimization",
        compute_fn=_compute,
        milestone_extension="4.98.0-RI9",
    )


@router.post("/models/coupled-mqc-mtupr/noise-breakdown-sweep", status_code=201)
def run_coupled_noise_breakdown_sweep(
    payload: CoupledNoiseSweepIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    scenarios = _scenarios_from_payload(payload.perturbation_scenarios)
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="practical_identifiability_noise_breakdown_sweep",
        result_key="noise_breakdown_sweep",
        milestone_extension="4.98.0-RI9",
        compute_fn=lambda effective_inputs: sweep_practical_identifiability_noise(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            stress_levels=payload.stress_levels,
            perturbation_scenarios=scenarios,
            target_parameters=payload.target_parameters,
            nuisance_parameters=payload.nuisance_parameters,
            sample_fractions=payload.sample_fractions,
            noise_sd_levels=payload.noise_sd_levels,
            seed=payload.seed,
            relative_span=payload.relative_span,
            grid_points=payload.grid_points,
            duration=payload.duration,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
            max_nfev=payload.max_nfev,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/minimal-assay-budget", status_code=201)
def run_coupled_minimal_assay_budget(
    payload: CoupledMinimalBudgetIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    scenarios = _scenarios_from_payload(payload.perturbation_scenarios)
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="minimal_assay_budget_optimization",
        result_key="minimal_assay_budget",
        milestone_extension="4.99.0-RI10",
        compute_fn=lambda effective_inputs: evaluate_minimal_assay_budget(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            base_layer=payload.base_layer,
            stress_levels=payload.stress_levels,
            perturbation_scenarios=scenarios,
            target_parameters=payload.target_parameters,
            nuisance_parameters=payload.nuisance_parameters,
            candidate_assay_ids=payload.candidate_assay_ids,
            timepoint_schedules=payload.timepoint_schedules,
            noise_sd=payload.noise_sd,
            seed=payload.seed,
            relative_span=payload.relative_span,
            grid_points=payload.grid_points,
            duration=payload.duration,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
            max_nfev=payload.max_nfev,
            rank_rtol=payload.rank_rtol,
            evaluate_k1_profiles=payload.evaluate_k1_profiles,
            max_pair_profiles=payload.max_pair_profiles,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/perturbation-mode-discriminability", status_code=201)
def run_coupled_mode_discriminability(
    payload: CoupledModeDiscriminabilityIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    resolved_modes = (
        [item.model_dump(mode="json") for item in payload.modes]
        if payload.modes is not None
        else None
    )
    resolved_layers = (
        {name: tuple(obs) for name, obs in payload.observation_layers.items()}
        if payload.observation_layers is not None
        else None
    )
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="perturbation_mode_discriminability_audit",
        result_key="mode_discriminability",
        milestone_extension="4.99.0-RI10",
        compute_fn=lambda effective_inputs: evaluate_perturbation_mode_discriminability(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            modes=resolved_modes,
            observation_layers=resolved_layers,
            stress_levels=payload.stress_levels,
            sample_fractions=payload.sample_fractions,
            noise_sd=payload.noise_sd,
            snr_separable_threshold=payload.snr_separable_threshold,
            duration=payload.duration,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/joint-nuisance-frontier", status_code=201)
def run_coupled_joint_nuisance_frontier(
    payload: CoupledJointFrontierIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="joint_full_parameter_nuisance_frontier",
        result_key="joint_nuisance_frontier",
        milestone_extension="4.100.0-RI11",
        compute_fn=lambda effective_inputs: evaluate_joint_nuisance_identifiability_frontier(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            design_ids=payload.design_ids,
            sample_fractions=payload.sample_fractions,
            nominal_oma1_efficacy=payload.nominal_oma1_efficacy,
            nominal_dele1_basal_shift=payload.nominal_dele1_basal_shift,
            noise_sd=payload.noise_sd,
            rel_se_threshold=payload.rel_se_threshold,
            run_nonlinear_profiles=payload.run_nonlinear_profiles,
            profile_design_ids=payload.profile_design_ids,
            profile_target_parameters=payload.profile_target_parameters,
            relative_span=payload.relative_span,
            grid_points=payload.grid_points,
            max_nfev=payload.max_nfev,
            seed=payload.seed,
            duration=payload.duration,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/compact-washout-pareto", status_code=201)
def run_coupled_compact_washout_pareto(
    payload: CoupledCompactWashoutParetoIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="compact_washout_assay_and_budget_pareto",
        result_key="compact_washout_pareto",
        milestone_extension="4.102.0-RI13",
        compute_fn=lambda effective_inputs: evaluate_compact_washout_pareto_frontier(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            analyzed_parameters=payload.analyzed_parameters,
            assay_ids=payload.assay_ids,
            schedule_ids=payload.schedule_ids,
            nominal_oma1_efficacy=payload.nominal_oma1_efficacy,
            nominal_dele1_basal_shift=payload.nominal_dele1_basal_shift,
            noise_sd=payload.noise_sd,
            rel_se_threshold=payload.rel_se_threshold,
            kinetic_nuisance_parameters=payload.kinetic_nuisance_parameters,
            max_nfev=payload.max_nfev,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/heteroscedastic-gls-reallocation", status_code=201)
def run_coupled_heteroscedastic_gls_reallocation(
    payload: CoupledHeteroscedasticWashoutGlsIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="heteroscedastic_gls_vs_ols_and_minimax_kl_allocation",
        result_key="heteroscedastic_gls_reallocation",
        milestone_extension="4.102.0-RI13",
        compute_fn=lambda effective_inputs: evaluate_heteroscedastic_gls_reallocation(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            arm_variance_ratios=payload.arm_variance_ratios,
            analyzed_parameters=payload.analyzed_parameters,
            assay_ids=payload.assay_ids,
            stress_levels=payload.stress_levels,
            pulse_duration=payload.pulse_duration,
            washout_duration=payload.washout_duration,
            sample_times=payload.sample_times,
            nominal_oma1_efficacy=payload.nominal_oma1_efficacy,
            nominal_dele1_basal_shift=payload.nominal_dele1_basal_shift,
            noise_sd=payload.noise_sd,
            rel_se_threshold=payload.rel_se_threshold,
            min_arm_replicate_fraction=payload.min_arm_replicate_fraction,
            kinetic_nuisance_parameters=payload.kinetic_nuisance_parameters,
            max_nfev=payload.max_nfev,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/covariance-aware-gls-design", status_code=201)
def run_coupled_covariance_aware_gls_design(
    payload: CoupledCovarianceAwareGlsDesignIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="non_diagonal_covariance_aware_gls_and_joint_temporal_design",
        result_key="covariance_aware_gls_design",
        milestone_extension="4.103.0-RI14",
        compute_fn=lambda effective_inputs: evaluate_covariance_aware_gls_design(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            arm_variance_ratios=payload.arm_variance_ratios,
            analyzed_parameters=payload.analyzed_parameters,
            assay_ids=payload.assay_ids,
            stress_levels=(0.0, 0.8) if payload.stress_levels is None else payload.stress_levels,
            pulse_duration=payload.pulse_duration,
            washout_duration=payload.washout_duration,
            sample_times=(1.5, 6.0, 14.0) if payload.sample_times is None else payload.sample_times,
            nominal_oma1_efficacy=payload.nominal_oma1_efficacy,
            nominal_dele1_basal_shift=payload.nominal_dele1_basal_shift,
            rho_ctrl=payload.rho_ctrl,
            rho_rep=payload.rho_rep,
            noise_sd=payload.noise_sd,
            rel_se_threshold=payload.rel_se_threshold,
            min_arm_replicate_fraction=payload.min_arm_replicate_fraction,
            optimize_temporal_schedule=payload.optimize_temporal_schedule,
            candidate_schedules=(
                [item.model_dump() for item in payload.candidate_schedules]
                if payload.candidate_schedules is not None
                else None
            ),
            kinetic_nuisance_parameters=payload.kinetic_nuisance_parameters,
            max_nfev=payload.max_nfev,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/integer-robust-washout-design", status_code=201)
def run_coupled_integer_robust_washout_design(
    payload: CoupledIntegerRobustWashoutIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="integer_replicate_quantization_and_maximin_corner_robustness",
        result_key="integer_robust_washout_design",
        milestone_extension="4.103.0-RI14",
        compute_fn=lambda effective_inputs: evaluate_integer_and_robust_washout_design(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            arm_variance_ratios=payload.arm_variance_ratios,
            analyzed_parameters=payload.analyzed_parameters,
            assay_ids=payload.assay_ids,
            stress_levels=(0.0, 0.8) if payload.stress_levels is None else payload.stress_levels,
            pulse_duration=payload.pulse_duration,
            washout_duration=payload.washout_duration,
            sample_times=(1.5, 6.0, 14.0) if payload.sample_times is None else payload.sample_times,
            replicate_budgets=payload.replicate_budgets,
            reference_replicates_per_arm=payload.reference_replicates_per_arm,
            min_replicates_per_arm=payload.min_replicates_per_arm,
            corner_regimes=(
                [item.model_dump() for item in payload.corner_regimes]
                if payload.corner_regimes is not None
                else None
            ),
            conservative_h3_basal_shift=payload.conservative_h3_basal_shift,
            rho_ctrl=payload.rho_ctrl,
            rho_rep=payload.rho_rep,
            noise_sd=payload.noise_sd,
            rel_se_threshold=payload.rel_se_threshold,
            kinetic_nuisance_parameters=payload.kinetic_nuisance_parameters,
            max_nfev=payload.max_nfev,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/correlated-mc-design-verification", status_code=201)
def run_coupled_mc_design_verification(
    payload: CoupledMcDesignVerificationIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="finite_sample_kronecker_mc_design_verification",
        result_key="correlated_mc_design_verification",
        milestone_extension="4.104.0-RI15",
        compute_fn=lambda effective_inputs: evaluate_covariance_mc_design_verification(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            stress_levels=(0.0, 0.8) if payload.stress_levels is None else payload.stress_levels,
            assays=payload.assay_ids,
            pulse_duration=payload.pulse_duration,
            washout_duration=payload.washout_duration,
            sample_times=(1.0, 5.0, 14.0) if payload.sample_times is None else payload.sample_times,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
            analyzed_parameters=payload.analyzed_parameters,
            kinetic_nuisance_parameters=payload.kinetic_nuisance_parameters,
            noise_sd=payload.noise_sd,
            relative_se_threshold=payload.rel_se_threshold,
            rho_ctrl=payload.rho_ctrl,
            rho_rep=payload.rho_rep,
            arm_variance_ratios=payload.arm_variance_ratios,
            reference_replicates_per_arm=payload.reference_replicates_per_arm,
            strategies=(
                [item.model_dump() for item in payload.strategies]
                if payload.strategies is not None
                else None
            ),
            n_mc_replicates=payload.n_mc_replicates,
            mc_seed=payload.mc_seed,
            max_nfev=payload.max_nfev,
            h3_basal_shift_truth=payload.h3_basal_shift_truth,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/hypothesis-discrimination", status_code=201)
def run_coupled_hypothesis_discrimination(
    payload: CoupledHypothesisDiscriminationIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="competing_hypothesis_bic_discrimination",
        result_key="hypothesis_discrimination",
        milestone_extension="4.100.0-RI11",
        compute_fn=lambda effective_inputs: evaluate_hypothesis_discrimination(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            design_ids=payload.design_ids,
            kinetic_nuisance_parameters=payload.kinetic_nuisance_parameters,
            sample_fractions=payload.sample_fractions,
            noise_sd=payload.noise_sd,
            mc_seeds=payload.mc_seeds,
            max_nfev=payload.max_nfev,
            duration=payload.duration,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/washout-recovery-frontier", status_code=201)
def run_coupled_washout_recovery_frontier(
    payload: CoupledWashoutFrontierIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="washout_recovery_11param_frontier",
        result_key="washout_recovery_frontier",
        milestone_extension="4.101.0-RI12",
        compute_fn=lambda effective_inputs: evaluate_washout_recovery_frontier(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            schedule_ids=payload.schedule_ids,
            assay_ids=payload.assay_ids,
            nominal_oma1_efficacy=payload.nominal_oma1_efficacy,
            nominal_dele1_basal_shift=payload.nominal_dele1_basal_shift,
            noise_sd=payload.noise_sd,
            rel_se_threshold=payload.rel_se_threshold,
            run_nonlinear_profiles=payload.run_nonlinear_profiles,
            profile_schedule_ids=payload.profile_schedule_ids,
            profile_target_parameters=payload.profile_target_parameters,
            profile_nuisance_parameters=payload.profile_nuisance_parameters,
            relative_span=payload.relative_span,
            grid_points=payload.grid_points,
            max_nfev=payload.max_nfev,
            seed=payload.seed,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        ),
    )


@router.post("/models/coupled-mqc-mtupr/washout-hypothesis-discrimination", status_code=201)
def run_coupled_washout_hypothesis_discrimination(
    payload: CoupledWashoutDiscriminationIn,
    db: Session = Depends(get_session),
    actor: Actor = Depends(require_roles("researcher", "curator", "admin")),
    x_request_id: str | None = Header(default=None),
):
    return _persist_coupled_ri8_diagnostic(
        db=db,
        payload=payload,
        actor=actor,
        x_request_id=x_request_id,
        analysis_kind="washout_competing_hypothesis_bic",
        result_key="washout_hypothesis_discrimination",
        milestone_extension="4.101.0-RI12",
        compute_fn=lambda effective_inputs: evaluate_washout_hypothesis_discrimination(
            initial=CoupledInitialState(**payload.initial.model_dump()),
            parameters=CoupledParameters(**payload.parameters.model_dump()),
            inputs=CoupledInputs(**effective_inputs),
            schedule_ids=payload.schedule_ids,
            assay_ids=payload.assay_ids,
            kinetic_nuisance_parameters=payload.kinetic_nuisance_parameters,
            noise_sd=payload.noise_sd,
            mc_seeds=payload.mc_seeds,
            max_nfev=payload.max_nfev,
            dt=payload.dt,
            max_output_points=payload.max_output_points,
        ),
    )
