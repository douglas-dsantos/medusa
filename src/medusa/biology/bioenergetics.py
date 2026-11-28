from __future__ import annotations
from dataclasses import dataclass
import math

@dataclass(frozen=True)
class OCRResult:
    total_ocr: float
    non_mitochondrial_ocr: float
    corrected_ocr: float
    rate_unit: str
    normalized_value: float | None
    normalization_basis: str | None


def correct_ocr(total_ocr: float, non_mitochondrial_ocr: float, rate_unit: str,
                normalization_denominator: float | None = None,
                normalization_basis: str | None = None) -> OCRResult:
    vals=(total_ocr,non_mitochondrial_ocr)
    if any(not math.isfinite(v) or v<0 for v in vals): raise ValueError("OCR values must be finite and non-negative")
    if not rate_unit.strip(): raise ValueError("rate_unit is required")
    corrected=total_ocr-non_mitochondrial_ocr
    if corrected < 0: raise ValueError("non-mitochondrial OCR cannot exceed total OCR")
    normalized=None
    if normalization_denominator is not None:
        if not math.isfinite(normalization_denominator) or normalization_denominator<=0: raise ValueError("normalization denominator must be positive")
        if not normalization_basis or not normalization_basis.strip(): raise ValueError("normalization_basis required with denominator")
        normalized=corrected/normalization_denominator
    elif normalization_basis is not None:
        raise ValueError("normalization_basis cannot be supplied without denominator")
    return OCRResult(total_ocr,non_mitochondrial_ocr,corrected,rate_unit,normalized,normalization_basis)

@dataclass(frozen=True)
class RedoxMeasurement:
    code: str
    value: float
    unit: str
    assay: str
    biological_compartment: str
    context_note: str

    def __post_init__(self):
        if not all(x.strip() for x in (self.code,self.unit,self.assay,self.biological_compartment,self.context_note)):
            raise ValueError("redox measurement requires code, unit, assay, compartment and context")
        if not math.isfinite(self.value): raise ValueError("redox value must be finite")


def interpret_redox(measurements: list[RedoxMeasurement]) -> dict:
    if not measurements: return {"status":"insufficient_data","measurements":[]}
    return {"status":"descriptive_only","measurements":[m.__dict__ for m in measurements],
            "warning":"redox markers are assay- and compartment-specific; no universal redox-health score is computed"}
