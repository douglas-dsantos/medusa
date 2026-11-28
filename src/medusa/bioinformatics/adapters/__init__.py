"""Operational multi-omics quantification and QC adapters (Etapa 7 / Marco 3)."""

from .epigenomics import execute_epigenomics_adapter
from .genomics import execute_genomics_adapter
from .lipidomics import execute_lipidomics_adapter
from .metabolomics import execute_metabolomics_adapter
from .proteomics import execute_proteomics_adapter
from .single_cell import execute_single_cell_pseudobulk_adapter
from .spatial_omics import execute_spatial_omics_adapter

__all__ = [
    "execute_epigenomics_adapter",
    "execute_genomics_adapter",
    "execute_lipidomics_adapter",
    "execute_metabolomics_adapter",
    "execute_proteomics_adapter",
    "execute_single_cell_pseudobulk_adapter",
    "execute_spatial_omics_adapter",
]

