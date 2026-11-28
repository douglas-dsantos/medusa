"""Strict Pydantic contracts for multi-omics bioinformatics intake, QC, and adapters (Etapa 7 / Marco 3)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictBioModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


ModalityId = Literal[
    "genomics",
    "epigenomics",
    "transcriptomics",
    "proteomics",
    "metabolomics",
    "lipidomics",
    "single_cell",
    "spatial_omics",
]

EpistemicCategory = Literal["observed", "derived", "estimated"]


class OmicsSampleEntry(StrictBioModel):
    sample_id: str = Field(min_length=1, max_length=160)
    condition: str = Field(min_length=1, max_length=120)
    biological_replicate_id: str = Field(min_length=1, max_length=160)
    donor_or_subject_id: str | None = Field(default=None, max_length=160)
    batch: str | None = Field(default=None, max_length=120)
    tissue: str | None = Field(default=None, max_length=160)


class OmicsContrastSpec(StrictBioModel):
    contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    numerator_condition: str = Field(min_length=1, max_length=120)
    denominator_condition: str = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def distinct_conditions(self):
        if self.numerator_condition == self.denominator_condition:
            raise ValueError("numerator_condition and denominator_condition must differ")
        return self


class OmicsIntakeValidationRequest(StrictBioModel):
    study_accession: str = Field(min_length=3, max_length=120)
    dataset_id: str | None = Field(default=None, max_length=120)
    data_scope: Literal["synthetic", "public_authorized", "restricted_pseudonymized"] = "synthetic"
    authorization_reference: str | None = Field(default=None, max_length=300)
    license_reference: str | None = Field(default=None, max_length=300)
    modality: ModalityId
    epistemological_status: EpistemicCategory = "observed"
    organism: str = Field(min_length=2, max_length=120)
    tissue: str = Field(min_length=2, max_length=160)
    domain_ids: list[str] = Field(default_factory=list, max_length=20)
    data_level: str = Field(min_length=2, max_length=80)
    feature_namespace: str = Field(min_length=2, max_length=80)
    quantification_or_assay_method: str = Field(min_length=2, max_length=160)
    software_versions: dict[str, str] = Field(min_length=1, max_length=40)
    reference_metadata: dict[str, str] = Field(default_factory=dict, max_length=40)
    feature_count: int = Field(ge=1, le=5_000_000)
    missing_value_fraction: float = Field(default=0.0, ge=0.0, le=1.0)
    artifact_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    samples: list[OmicsSampleEntry] = Field(min_length=2, max_length=2000)

    @field_validator("domain_ids")
    @classmethod
    def unique_domains(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("domain_ids must be unique")
        return value

    @model_validator(mode="after")
    def validate_intake_governance(self):
        sample_ids = [s.sample_id for s in self.samples]
        if len(set(sample_ids)) != len(sample_ids):
            raise ValueError("sample_id values must be unique")
        if self.data_scope != "synthetic" and not (self.authorization_reference and self.license_reference):
            raise ValueError("non-synthetic data require explicit authorization_reference and license_reference")
        return self


class BaseOmicsAnalysisMetadata(StrictBioModel):
    analysis_id: str | None = Field(
        default=None,
        min_length=6,
        max_length=120,
        pattern=r"^MO-[A-Z0-9][A-Za-z0-9_-]{2,112}$",
    )
    dataset_id: str = Field(min_length=2, max_length=120)
    study_accession: str = Field(min_length=3, max_length=120)
    organism: str = Field(min_length=2, max_length=120)
    tissue: str = Field(min_length=2, max_length=160)
    domain_ids: list[str] = Field(default_factory=list, max_length=20)
    data_level: str = Field(min_length=2, max_length=80)
    feature_namespace: str = Field(min_length=2, max_length=80)
    quantification_or_assay_method: str = Field(min_length=2, max_length=160)
    software_versions: dict[str, str] = Field(min_length=1, max_length=40)
    reference_metadata: dict[str, str] = Field(default_factory=dict, max_length=40)
    contrasts: list[OmicsContrastSpec] = Field(default_factory=list, max_length=20)
    fdr_threshold: float = Field(default=0.05, gt=0.0, lt=1.0)
    model_version_ids: list[str] = Field(default_factory=list, max_length=20)
    evidence_claim_ids: list[str] = Field(default_factory=list, max_length=50)
    variable_context_codes: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("domain_ids", "model_version_ids", "evidence_claim_ids", "variable_context_codes")
    @classmethod
    def unique_string_lists(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("duplicate identifiers are not allowed")
        return value

    @model_validator(mode="after")
    def validate_unique_contrasts(self):
        cids = [c.contrast_id for c in self.contrasts]
        if len(set(cids)) != len(cids):
            raise ValueError("contrast_id values must be unique")
        return self


class ProteomicsAnalysisMetadata(BaseOmicsAnalysisMetadata):
    normalization_method: Literal["median_centering", "none"] = "median_centering"
    log2_transform_policy: Literal["auto", "apply_log2", "already_log2"] = "auto"
    min_valid_replicates_per_group: int = Field(default=2, ge=2, le=100)
    missing_fraction_block_threshold: float = Field(default=0.50, gt=0.0, le=1.0)


class MetabolomicsAnalysisMetadata(BaseOmicsAnalysisMetadata):
    normalization_method: Literal["internal_standard_and_log2", "median_and_log2", "log2_only"] = "median_and_log2"
    qc_rsd_threshold: float = Field(default=0.30, gt=0.0, le=2.0)
    blank_ratio_threshold: float = Field(default=0.20, gt=0.0, le=1.0)
    min_pooled_qc_injections: int = Field(default=2, ge=0, le=50)
    internal_standard_feature_id: str | None = Field(default=None, min_length=1, max_length=160)


class SingleCellPseudobulkMetadata(BaseOmicsAnalysisMetadata):
    min_umi_per_cell: int = Field(default=500, ge=0, le=1_000_000)
    min_genes_per_cell: int = Field(default=200, ge=0, le=100_000)
    max_pct_mt: float = Field(default=20.0, gt=0.0, le=100.0)
    min_cells_per_donor_celltype: int = Field(default=10, ge=1, le=10_000)
    min_donors_per_condition: int = Field(default=2, ge=2, le=500)
    target_cell_types: list[str] = Field(default_factory=list, max_length=100)


class GenomicsAnalysisMetadata(BaseOmicsAnalysisMetadata):
    min_mean_depth: float = Field(default=20.0, ge=0.0, le=10_000.0)
    max_contamination_estimate: float = Field(default=0.05, gt=0.0, le=1.0)
    min_vaf: float = Field(default=0.05, ge=0.0, le=1.0)
    min_gq: float = Field(default=20.0, ge=0.0, le=100.0)
    min_titv_ratio: float = Field(default=1.2, ge=0.0, le=10.0)
    max_titv_ratio: float = Field(default=3.5, gt=0.0, le=20.0)
    min_carriers_per_group: int = Field(default=1, ge=1, le=500)


class EpigenomicsAnalysisMetadata(BaseOmicsAnalysisMetadata):
    min_frip_or_conversion_pct: float = Field(default=0.10, ge=0.0, le=100.0)
    min_valid_replicates_per_group: int = Field(default=2, ge=2, le=100)
    missing_fraction_block_threshold: float = Field(default=0.50, gt=0.0, le=1.0)
    differential_metric: Literal["auto", "m_value", "log2_peak"] = "auto"


class LipidomicsAnalysisMetadata(BaseOmicsAnalysisMetadata):
    normalization_method: Literal["class_internal_std_and_log2", "median_and_log2", "log2_only"] = "median_and_log2"
    qc_rsd_threshold: float = Field(default=0.30, gt=0.0, le=2.0)
    blank_ratio_threshold: float = Field(default=0.20, gt=0.0, le=1.0)
    min_pooled_qc_injections: int = Field(default=2, ge=0, le=50)
    min_recovery_pct: float = Field(default=60.0, ge=0.0, le=100.0)
    max_recovery_pct: float = Field(default=140.0, gt=0.0, le=500.0)


class SpatialOmicsAnalysisMetadata(BaseOmicsAnalysisMetadata):
    min_counts_per_spot: int = Field(default=200, ge=0, le=10_000_000)
    min_features_per_spot: int = Field(default=100, ge=0, le=100_000)
    max_pct_mt: float = Field(default=25.0, gt=0.0, le=100.0)
    min_spots_per_donor_niche: int = Field(default=5, ge=1, le=100_000)
    min_donors_per_condition: int = Field(default=2, ge=2, le=500)
    knn_neighbors: int = Field(default=6, ge=1, le=50)
    target_niches: list[str] = Field(default_factory=list, max_length=100)
