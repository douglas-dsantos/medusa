"""Etapa 7 / Marco 3 Multi-Omics Bioinformatics Engine package."""

from medusa.bioinformatics.api import router as bioinformatics_router
from medusa.bioinformatics.catalog import MODALITY_BY_ID, OMICS_MODALITY_SPECS, OmicsModalitySpec
from medusa.bioinformatics.contracts import (
    MetabolomicsAnalysisMetadata,
    OmicsContrastSpec,
    OmicsIntakeValidationRequest,
    OmicsSampleEntry,
    ProteomicsAnalysisMetadata,
    SingleCellPseudobulkMetadata,
)
from medusa.bioinformatics.engine import (
    create_and_persist_multiomics_analysis,
    get_multiomics_analysis,
    list_bioinformatics_workflows,
    list_multiomics_analyses,
    validate_omics_intake,
)

__all__ = [
    "MODALITY_BY_ID",
    "MetabolomicsAnalysisMetadata",
    "OMICS_MODALITY_SPECS",
    "OmicsContrastSpec",
    "OmicsIntakeValidationRequest",
    "OmicsModalitySpec",
    "OmicsSampleEntry",
    "ProteomicsAnalysisMetadata",
    "SingleCellPseudobulkMetadata",
    "bioinformatics_router",
    "create_and_persist_multiomics_analysis",
    "get_multiomics_analysis",
    "list_bioinformatics_workflows",
    "list_multiomics_analyses",
    "validate_omics_intake",
]
