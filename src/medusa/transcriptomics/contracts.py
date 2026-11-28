from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


DataLevel = Literal[
    "raw_counts",
    "estimated_counts",
    "normalized_counts",
    "log2_normalized",
    "vst",
    "rlog",
    "tpm",
    "fpkm",
]


class ContrastSpec(StrictModel):
    contrast_id: str = Field(min_length=2, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
    numerator_condition: str = Field(min_length=1, max_length=120)
    denominator_condition: str = Field(min_length=1, max_length=120)
    question: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def distinct_conditions(self):
        if self.numerator_condition == self.denominator_condition:
            raise ValueError("contrast numerator and denominator conditions must differ")
        return self


class TranscriptomicsMetadata(StrictModel):
    analysis_id: str = Field(min_length=6, max_length=120, pattern=r"^TX-[A-Za-z0-9][A-Za-z0-9_-]{2,112}$")
    dataset_id: str = Field(min_length=3, max_length=120)
    study_accession: str = Field(min_length=3, max_length=80)
    organism: str = Field(min_length=2, max_length=120)
    tissue: str = Field(min_length=2, max_length=160)
    cell_type: str = Field(default="unspecified", min_length=2, max_length=160)
    assay: str = Field(min_length=2, max_length=120)
    library_protocol: str = Field(default="unspecified", min_length=2, max_length=160)
    data_level: DataLevel
    quantification_method: str = Field(default="not_applicable", min_length=2, max_length=80)
    quantification_version: str | None = Field(default=None, max_length=80)
    genome_assembly: str | None = Field(default=None, max_length=80)
    annotation_release: str | None = Field(default=None, max_length=120)
    normalization_method: str | None = Field(default=None, max_length=160)
    transformation_method: str | None = Field(default=None, max_length=160)
    reference_condition: str | None = Field(default=None, max_length=120)
    contrasts: list[ContrastSpec] = Field(default_factory=list, max_length=100)
    differential_method: str | None = Field(default=None, max_length=100)
    differential_method_version: str | None = Field(default=None, max_length=80)
    differential_design_formula: str | None = Field(default=None, max_length=500)
    multiple_testing_method: str | None = Field(default=None, max_length=80)
    fdr_threshold: float = Field(default=0.05, gt=0.0, lt=1.0)
    absolute_log2_fold_change_threshold: float = Field(default=0.0, ge=0.0, le=100.0)
    analysis_plan_status: Literal["predeclared", "exploratory_posthoc"] = "exploratory_posthoc"
    analysis_plan_reference: str | None = Field(default=None, max_length=300)
    gene_set_library_name: str | None = Field(default=None, max_length=200)
    gene_set_library_version: str | None = Field(default=None, max_length=120)
    gene_set_license_reference: str | None = Field(default=None, max_length=300)
    model_version_ids: list[str] = Field(default_factory=list, max_length=20)
    evidence_claim_ids: list[str] = Field(default_factory=list, max_length=100)
    variable_context_codes: list[str] = Field(default_factory=list, max_length=100)
    allow_unmatched_differential_gene_ids: bool = False

    @field_validator("contrasts")
    @classmethod
    def unique_contrasts(cls, value):
        ids = [item.contrast_id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("contrast_id values must be unique")
        return value

    @model_validator(mode="after")
    def validate_analysis_contract(self):
        if len(set(self.model_version_ids)) != len(self.model_version_ids):
            raise ValueError("model_version_ids cannot contain duplicates")
        if len(set(self.evidence_claim_ids)) != len(self.evidence_claim_ids):
            raise ValueError("evidence_claim_ids cannot contain duplicates")
        if len(set(self.variable_context_codes)) != len(self.variable_context_codes):
            raise ValueError("variable_context_codes cannot contain duplicates")
        if self.data_level in {"raw_counts", "estimated_counts"}:
            if self.quantification_method in {"not_applicable", "unknown"}:
                raise ValueError("count-level data require a declared quantification_method")
            if not self.quantification_version:
                raise ValueError("count-level data require quantification_version")
        if self.data_level == "normalized_counts" and not self.normalization_method:
            raise ValueError("normalized_counts require normalization_method")
        if self.data_level in {"log2_normalized", "vst", "rlog", "tpm", "fpkm"}:
            if not (self.normalization_method or self.transformation_method):
                raise ValueError("transformed/abundance data require a declared normalization_method or transformation_method")
        if self.data_level in {"log2_normalized", "vst", "rlog"} and not self.reference_condition:
            raise ValueError("transformed expression signatures require an explicit reference_condition")
        if self.analysis_plan_status == "predeclared" and not self.analysis_plan_reference:
            raise ValueError("predeclared analysis_plan_status requires analysis_plan_reference")
        if self.gene_set_library_name and not self.gene_set_library_version:
            raise ValueError("gene_set_library_version is required when gene_set_library_name is supplied")
        if self.gene_set_library_name and not self.gene_set_license_reference:
            raise ValueError("gene_set_license_reference is required when gene_set_library_name is supplied")
        return self


class SampleRecord(StrictModel):
    sample_id: str = Field(min_length=1, max_length=160)
    condition: str = Field(min_length=1, max_length=120)
    biological_replicate_id: str = Field(min_length=1, max_length=160)
    technical_replicate_id: str | None = Field(default=None, max_length=160)
    batch: str | None = Field(default=None, max_length=120)
    tissue: str | None = Field(default=None, max_length=160)
    cell_type: str | None = Field(default=None, max_length=160)


class AnalysisLink(StrictModel):
    model_version_id: str | None = Field(default=None, max_length=160)
    claim_id: str | None = Field(default=None, max_length=120)
    variable_code: str | None = Field(default=None, max_length=120)
    relation: Literal[
        "methodological_context",
        "background_context",
        "candidate_proxy_mapping",
        "contradictory_context",
    ]
    rationale: str = Field(min_length=10, max_length=1000)

    @model_validator(mode="after")
    def exactly_one_target(self):
        targets = [self.model_version_id, self.claim_id, self.variable_code]
        if sum(item is not None for item in targets) != 1:
            raise ValueError("each analysis link must identify exactly one target")
        return self
