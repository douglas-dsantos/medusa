from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
import math
from .common import BiologicalContext, EvidenceRecord

class SASPClass(str,Enum):
    CYTOKINE="cytokine"; CHEMOKINE="chemokine"; PROTEASE="protease"; ECM="extracellular_matrix_regulator"; GROWTH_FACTOR="growth_factor"; OTHER="other"

@dataclass(frozen=True)
class SASPFactor:
    analyte: str
    value: float
    unit: str
    factor_class: SASPClass
    assay: str
    evidence: EvidenceRecord

@dataclass(frozen=True)
class SASPProfile:
    context: BiologicalContext
    factors: tuple[SASPFactor,...]

    def __post_init__(self):
        if not self.factors: raise ValueError("SASP profile requires at least one measured factor")
        for f in self.factors:
            if not f.analyte.strip() or not f.unit.strip() or not f.assay.strip(): raise ValueError("incomplete SASP factor")
            if not math.isfinite(f.value): raise ValueError("SASP factor values must be finite")
            if f.evidence.context != self.context: raise ValueError("SASP evidence context mismatch")

    def describe(self):
        counts={k.value:0 for k in SASPClass}
        for f in self.factors: counts[f.factor_class.value]+=1
        return {"context":self.context.__dict__,"factor_count":len(self.factors),"class_counts":counts,
                "analytes":[f.analyte for f in self.factors],
                "warning":"SASP is heterogeneous and time-/cell-/tissue-dependent; do not calculate a universal senescence or inflammation score"}
