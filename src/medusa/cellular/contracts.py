"""Strict Pydantic input contracts for MEDUSA four-layer cellular modules."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from medusa.biology.common import BiologicalContext, EvidenceKind, EvidenceRecord


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CellularContextIn(StrictModel):
    species: str = Field(min_length=1, max_length=120)
    tissue: str = Field(min_length=1, max_length=160)
    cell_type: str = Field(default="unspecified", min_length=1, max_length=160)
    model_system: str = Field(default="synthetic_in_silico", min_length=1, max_length=160)
    condition: str = Field(default="synthetic_scenario", min_length=1, max_length=200)

    def to_domain(self) -> BiologicalContext:
        return BiologicalContext(**self.model_dump())


class CellularEvidenceIn(StrictModel):
    source_id: str = Field(min_length=1, max_length=300)
    evidence_kind: Literal[
        "review",
        "observational",
        "perturbation",
        "genetic_perturbation",
        "pharmacological_perturbation",
        "rescue",
        "independent_validation",
    ]
    context: CellularContextIn
    assay_or_design: str = Field(min_length=1, max_length=300)
    result_summary: str = Field(min_length=1, max_length=2000)
    limitations: str = Field(min_length=1, max_length=2000)
    independent: bool = False

    def to_domain(self) -> EvidenceRecord:
        return EvidenceRecord(
            source_id=self.source_id,
            evidence_kind=EvidenceKind(self.evidence_kind),
            context=self.context.to_domain(),
            assay_or_design=self.assay_or_design,
            result_summary=self.result_summary,
            limitations=self.limitations,
            independent=self.independent,
        )


class CellularEvidenceLinkIn(StrictModel):
    claim_id: str = Field(min_length=2, max_length=120)
    relation: str = Field(default="mechanistic_context", min_length=2, max_length=80)


class AutophagyQCIn(StrictModel):
    flux_assay_mode: Literal[
        "static_marker_only",
        "lysosomal_inhibitor_clamp",
        "tandem_reporter_flux",
        "longitudinal_chase",
    ] = "lysosomal_inhibitor_clamp"
    bafilomycin_or_cq_delta: Literal["observed_increase", "no_delta", "not_measured"] = "observed_increase"
    lysosomal_ph_or_cathepsin_qc: Literal["passed", "impaired", "not_measured"] = "passed"
    lc3_ii_trend: Literal["increased", "unchanged", "decreased", "not_measured"] = "increased"
    p62_trend: Literal["decreased", "unchanged", "accumulated", "not_measured"] = "decreased"
    claims_autophagic_flux_change: bool = False


class DnaRepairQCIn(StrictModel):
    damage_assay_type: Literal[
        "gamma_h2ax_foci",
        "comet_alkaline_neutral",
        "rad51_53bp1_colocalization",
        "wgs_somatic_variant",
        "telomere_tif_assay",
        "panel_multi_assay",
    ] = "panel_multi_assay"
    pathway_specificity_measured: Literal["both_nhej_and_hr", "single_pathway_only", "unspecified"] = (
        "both_nhej_and_hr"
    )
    cell_cycle_phase_controlled: bool = True
    telomere_dysfunction_confounder_checked: bool = True
    claims_biological_age_from_mutation_rate: bool = False


class EpigeneticQCIn(StrictModel):
    assay_platform: Literal[
        "wgbs",
        "rrbs",
        "epic_850k",
        "atac_seq",
        "cut_and_run_chip",
        "clock_composite_only",
    ] = "cut_and_run_chip"
    cell_type_composition_deconvolved: bool = True
    batch_control_verified: bool = True
    bisulfite_conversion_qc_passed: bool = True
    cofactor_state_measured: bool = True
    claims_epigenetic_clock_biological_age: bool = False


class StemCellQCIn(StrictModel):
    functional_potency_assay: Literal[
        "serial_transplantation",
        "clonal_colony_cfu",
        "lineage_tracing",
        "surface_marker_flow_only",
        "sc_transcriptomic_signature_only",
    ] = "clonal_colony_cfu"
    genomic_stability_checked: bool = True
    niche_inflammation_controlled: bool = True
    asymmetric_division_verified: bool = False
    claims_clinical_regeneration_or_rejuvenation: bool = False


class BaseCellularRunIn(StrictModel):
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

    @model_validator(mode="after")
    def validate_common_contract(self):
        if self.run_id and not self.run_id.startswith("CELL-"):
            raise ValueError("cellular run_id must start with 'CELL-'")
        if self.duration / self.dt > 100_000:
            raise ValueError("duration/dt would exceed 100,000 integration steps")
        if len(set(self.domain_ids)) != len(self.domain_ids):
            raise ValueError("domain_ids cannot contain duplicates")
        if len(set(self.input_measurement_ids)) != len(self.input_measurement_ids):
            raise ValueError("input_measurement_ids cannot contain duplicates")
        if len(set(self.output_variable_codes.values())) != len(self.output_variable_codes):
            raise ValueError("one Data Core variable cannot map to multiple cellular states")
        claim_ids = [item.claim_id for item in self.evidence_links]
        if len(set(claim_ids)) != len(claim_ids):
            raise ValueError("evidence_links cannot contain duplicate claim_id values")
        return self


class AutophagyRunIn(BaseCellularRunIn):
    assay_qc: AutophagyQCIn = Field(default_factory=AutophagyQCIn)


class DnaRepairRunIn(BaseCellularRunIn):
    assay_qc: DnaRepairQCIn = Field(default_factory=DnaRepairQCIn)


class EpigeneticRunIn(BaseCellularRunIn):
    assay_qc: EpigeneticQCIn = Field(default_factory=EpigeneticQCIn)


class StemCellRunIn(BaseCellularRunIn):
    assay_qc: StemCellQCIn = Field(default_factory=StemCellQCIn)

