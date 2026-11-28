from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class IntelligencePoint:
    measurement_id: str
    subject_id: str
    dataset_id: str
    domain_id: str
    variable_code: str
    value: float
    unit: str
    observed_at: datetime
    provenance: str
    quality_status: str
    biological_scale: str
    visit_id: str | None = None
    visit_date: date | None = None
    replicate_group_id: str | None = None
    replicate_type: str | None = None
    method_version: str | None = None

    @property
    def collection_date(self) -> str:
        return self.observed_at.date().isoformat()
