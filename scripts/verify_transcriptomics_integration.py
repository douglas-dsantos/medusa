from __future__ import annotations

import json
from pathlib import Path

from medusa.api.main import app
from medusa.database import Base
from medusa.domain.models import IMMUTABLE_RECORD_TYPES, TranscriptomicsAnalysis, TranscriptomicsAnalysisLink
from medusa.transcriptomics.pipeline import ENGINE_VERSION, SIGNATURES

REQUIRED_ROUTES = {
    ("POST", "/biology/transcriptomics/analyses"),
    ("GET", "/biology/transcriptomics/analyses"),
    ("GET", "/biology/transcriptomics/analyses/{analysis_id}"),
}


def main() -> None:
    routes = set()
    http_methods = {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            if method.upper() in http_methods:
                routes.add((method.upper(), path))
    missing = sorted(REQUIRED_ROUTES - routes)
    assert not missing, f"missing transcriptomics routes: {missing}"
    assert "transcriptomics_analyses" in Base.metadata.tables
    assert "transcriptomics_analysis_links" in Base.metadata.tables
    assert TranscriptomicsAnalysis in IMMUTABLE_RECORD_TYPES
    assert TranscriptomicsAnalysisLink in IMMUTABLE_RECORD_TYPES
    assert ENGINE_VERSION == "1.0.0"
    assert len(SIGNATURES) == 3
    output = {
        "integration_release": "4.93.0-RI3",
        "transcriptomics_engine_version": ENGINE_VERSION,
        "routes_verified": sorted([f"{method} {path}" for method, path in REQUIRED_ROUTES]),
        "tables_verified": ["transcriptomics_analyses", "transcriptomics_analysis_links"],
        "append_only_models_verified": True,
        "candidate_signature_panels": sorted(SIGNATURES),
        "raw_read_quantification_executed": False,
        "differential_statistics_executed": False,
        "parameter_calibration_executed": False,
        "clinical_use_authorized": False,
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
