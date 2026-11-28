from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
import math
from typing import Optional

class Provenance(str, Enum):
    OBSERVED = "observed"
    DERIVED = "derived"
    ESTIMATED = "estimated"
    SIMULATED = "simulated"

class EvidenceKind(str, Enum):
    REVIEW = "review"
    OBSERVATIONAL = "observational"
    PERTURBATION = "perturbation"
    GENETIC_PERTURBATION = "genetic_perturbation"
    PHARMACOLOGICAL_PERTURBATION = "pharmacological_perturbation"
    RESCUE = "rescue"
    VALIDATION = "independent_validation"

@dataclass(frozen=True)
class BiologicalContext:
    species: str
    tissue: str
    cell_type: str = "unspecified"
    model_system: str = "unspecified"
    condition: str = "unspecified"

    def __post_init__(self):
        for name in ("species", "tissue", "cell_type", "model_system", "condition"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"{name} must be explicit; use 'unspecified' when unknown")

@dataclass(frozen=True)
class EvidenceRecord:
    source_id: str
    evidence_kind: EvidenceKind
    context: BiologicalContext
    assay_or_design: str
    result_summary: str
    limitations: str
    independent: bool = False

    def __post_init__(self):
        for name in ("source_id", "assay_or_design", "result_summary", "limitations"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"{name} is required")

    @property
    def supports_perturbation_inference(self) -> bool:
        return self.evidence_kind in {
            EvidenceKind.PERTURBATION,
            EvidenceKind.GENETIC_PERTURBATION,
            EvidenceKind.PHARMACOLOGICAL_PERTURBATION,
            EvidenceKind.RESCUE,
        }

@dataclass(frozen=True)
class Observation:
    code: str
    value: float
    unit: str
    provenance: Provenance
    context: BiologicalContext
    assay_id: Optional[str] = None
    source_id: Optional[str] = None
    model_version: Optional[str] = None
    uncertainty: Optional[float] = None

    def __post_init__(self):
        if not self.code.strip() or not self.unit.strip():
            raise ValueError("code and unit are required")
        if not math.isfinite(float(self.value)):
            raise ValueError("value must be finite")
        if self.uncertainty is not None and (not math.isfinite(self.uncertainty) or self.uncertainty < 0):
            raise ValueError("uncertainty must be finite and non-negative")
        if self.provenance in {Provenance.OBSERVED, Provenance.DERIVED} and not (self.assay_id or self.source_id):
            raise ValueError("observed/derived observations require assay_id or source_id")
        if self.provenance in {Provenance.ESTIMATED, Provenance.SIMULATED} and not self.model_version:
            raise ValueError("estimated/simulated observations require model_version")
