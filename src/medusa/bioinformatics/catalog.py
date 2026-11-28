"""Multi-omics modality catalog for MEDUSA Bioinformatics Engine (Etapa 7 / Marco 3)."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class OmicsModalitySpec:
    modality_id: str
    display_name: str
    biological_level: str
    investigates: str
    feature_namespaces: tuple[str, ...]
    ontology_standards: tuple[str, ...]
    valid_data_levels: tuple[str, ...]
    required_reference_fields: tuple[str, ...]
    qc_requirements: tuple[str, ...]
    prohibited_inferences: tuple[str, ...]
    implementation_status: str
    pilot_studies: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        data = asdict(self)
        for key in (
            "feature_namespaces",
            "ontology_standards",
            "valid_data_levels",
            "required_reference_fields",
            "qc_requirements",
            "prohibited_inferences",
            "pilot_studies",
        ):
            data[key] = list(data[key])
        return data


OMICS_MODALITY_SPECS: tuple[OmicsModalitySpec, ...] = (
    OmicsModalitySpec(
        modality_id="genomics",
        display_name="Genomics",
        biological_level="DNA sequence & structural variation",
        investigates="Germline/somatic SNVs, indels, copy-number variants, and mutational signatures.",
        feature_namespaces=("HGVS", "dbSNP", "Ensembl_Gene", "HGNC"),
        ontology_standards=("SO", "EFO", "MONDO"),
        valid_data_levels=("raw_reads", "aligned_bam_cram", "raw_vcf_calls", "filtered_variant_table"),
        required_reference_fields=("genome_assembly", "reference_digest"),
        qc_requirements=(
            "mean_depth_and_coverage_uniformity",
            "contamination_and_sample_swap_check",
            "ti_tv_and_call_rate_audit",
        ),
        prohibited_inferences=(
            "Variant presence alone does not establish penetrance, causality, or aging rate without genetic/functional validation.",
        ),
        implementation_status="operational_adapter",
    ),
    OmicsModalitySpec(
        modality_id="epigenomics",
        display_name="Epigenomics",
        biological_level="DNA methylation, chromatin accessibility & histone marks",
        investigates="CpG methylation, ATAC-seq accessibility, ChIP-seq / CUT&Tag regulatory state.",
        feature_namespaces=("Illumina_CpG", "ENCODE_cCRE", "Ensembl_Gene", "HGNC"),
        ontology_standards=("SO", "CL", "UBERON"),
        valid_data_levels=("raw_signal", "beta_values", "m_values", "peak_counts", "normalized_peaks"),
        required_reference_fields=("genome_assembly", "annotation_release"),
        qc_requirements=(
            "bisulfite_conversion_or_frip_score",
            "cell_composition_deconvolution_audit",
            "batch_and_array_beadchip_balance",
        ),
        prohibited_inferences=(
            "DNA methylation clock residuals must not be emitted as validated organ biological age or causal tissue damage.",
        ),
        implementation_status="operational_adapter",
    ),
    OmicsModalitySpec(
        modality_id="transcriptomics",
        display_name="Transcriptomics",
        biological_level="Bulk RNA expression & isoform quantification",
        investigates="Gene- and transcript-level differential abundance, pathway ORA, and ISR/MQC attenuation context.",
        feature_namespaces=("Ensembl_Gene", "Ensembl_Transcript", "HGNC", "NCBI_Gene"),
        ontology_standards=("GO", "Reactome", "CL", "UBERON"),
        valid_data_levels=(
            "raw_counts",
            "estimated_counts",
            "normalized_counts",
            "log2_normalized",
            "vst",
            "rlog",
            "tpm",
            "fpkm",
        ),
        required_reference_fields=("genome_assembly", "annotation_release", "quantification_method"),
        qc_requirements=(
            "library_size_and_detection_rate",
            "replicate_dispersion_and_outlier_leverage",
            "strict_separation_of_normalized_vs_raw_counts",
        ),
        prohibited_inferences=(
            "mRNA abundance does not measure protein abundance, phosphorylation, enzyme flux, OCR, or MQC physiological parameters.",
        ),
        implementation_status="operational_pilot",
        pilot_studies=("GSE134986",),
    ),
    OmicsModalitySpec(
        modality_id="proteomics",
        display_name="Proteomics",
        biological_level="Protein abundance & post-translational modifications",
        investigates="LC-MS/MS quantitative proteomics, phosphoproteomics, ubiquitination, and cleaved effectors (e.g. OMA1/DELE1).",
        feature_namespaces=("UniProtKB", "HGNC", "PhosphoSitePlus", "PSI-MOD"),
        ontology_standards=("PR", "PSI-MS", "GO", "CL"),
        valid_data_levels=(
            "raw_spectra_mzml",
            "peptide_intensities",
            "protein_group_lfq",
            "log2_normalized_protein",
            "ptm_site_ratios",
        ),
        required_reference_fields=("sequence_database_version", "quantification_method"),
        qc_requirements=(
            "peptide_and_protein_fdr_control",
            "missingness_mechanism_audit_mar_vs_mnar",
            "tmt_irs_or_ms_batch_normalization_audit",
        ),
        prohibited_inferences=(
            "Total protein abundance does not guarantee catalytic activity or complex assembly without site/activity assays.",
        ),
        implementation_status="operational_adapter",
    ),
    OmicsModalitySpec(
        modality_id="metabolomics",
        display_name="Metabolomics",
        biological_level="Small-molecule metabolites & central energy intermediates",
        investigates="Targeted and untargeted metabolite pools, redox ratios (NAD+/NADH, GSH/GSSG), and isotope tracing context.",
        feature_namespaces=("HMDB", "ChEBI", "KEGG_Compound", "PubChem_CID"),
        ontology_standards=("CHEBI", "MSIO", "OBI"),
        valid_data_levels=(
            "raw_chromatograms_mzml",
            "peak_areas",
            "internal_standard_normalized",
            "absolute_micromolar_concentration",
            "isotopologue_fractions",
        ),
        required_reference_fields=("spectral_library_version", "chromatography_method"),
        qc_requirements=(
            "pooled_qc_rsd_drift_audit",
            "blank_subtraction_and_carryover_check",
            "msi_identification_confidence_level",
        ),
        prohibited_inferences=(
            "Static metabolite pool sizes cannot distinguish synthesis vs consumption flux without isotope tracing or kinetic assays.",
        ),
        implementation_status="operational_adapter",
    ),
    OmicsModalitySpec(
        modality_id="lipidomics",
        display_name="Lipidomics",
        biological_level="Membrane, storage & signaling lipid species",
        investigates="Cardiolipin, phospholipids, ceramides, sphingolipids, and oxidized lipid remodeling.",
        feature_namespaces=("LIPID_MAPS", "SwissLipids", "ChEBI"),
        ontology_standards=("LIPID_MAPS", "CHEBI", "GO"),
        valid_data_levels=(
            "raw_lcms_spectra",
            "species_peak_areas",
            "class_internal_std_normalized",
            "molar_species_concentration",
        ),
        required_reference_fields=("lipid_library_version", "adduct_and_chain_resolution_policy"),
        qc_requirements=(
            "internal_standard_spike_recovery",
            "isobaric_overlap_and_adduct_disambiguation",
            "extraction_blank_background_filter",
        ),
        prohibited_inferences=(
            "Bulk lipid class shifts do not demonstrate organelle membrane permeability transition without structural/functional assays.",
        ),
        implementation_status="operational_adapter",
    ),
    OmicsModalitySpec(
        modality_id="single_cell",
        display_name="Single-cell Omics",
        biological_level="Single-cell resolution RNA/chromatin/multimodal states",
        investigates="Cell-type proportion shifts, state heterogeneity, stress subpopulations, and SenMayo/ISR state localization.",
        feature_namespaces=("Ensembl_Gene", "HGNC", "CL"),
        ontology_standards=("CL", "UBERON", "HCAO"),
        valid_data_levels=(
            "raw_barcoded_reads",
            "sparse_umi_counts_h5ad",
            "ambient_corrected_counts",
            "log_normalized_cells",
        ),
        required_reference_fields=("genome_assembly", "annotation_release", "cell_annotation_reference"),
        qc_requirements=(
            "doublet_and_ambient_rna_filtering",
            "mitochondrial_fraction_and_umi_floor_sensitivity",
            "donor_level_pseudobulk_to_prevent_pseudoreplication",
        ),
        prohibited_inferences=(
            "Cell-level test p-values treating cells as independent replicates violate donor-level statistical independence.",
        ),
        implementation_status="operational_adapter",
    ),
    OmicsModalitySpec(
        modality_id="spatial_omics",
        display_name="Spatial Omics",
        biological_level="Spatially resolved tissue microarchitecture",
        investigates="Transcript/protein microenvironments across tissue niches, vascular proximity, and fibrotic remodeling.",
        feature_namespaces=("Ensembl_Gene", "UniProtKB", "HGNC"),
        ontology_standards=("UBERON", "CL", "OME"),
        valid_data_levels=(
            "raw_spatial_reads_and_images",
            "spot_or_cell_counts",
            "registered_spatial_expression",
            "niche_segmented_table",
        ),
        required_reference_fields=("genome_assembly", "image_registration_version"),
        qc_requirements=(
            "tissue_boundary_and_fiducial_alignment_audit",
            "spot_diffusion_and_segmentation_leakage_check",
            "biological_specimen_level_replication",
        ),
        prohibited_inferences=(
            "Spatial neighborhood co-expression is associational and does not prove paracrine causal signaling without perturbation.",
        ),
        implementation_status="operational_adapter",
    ),
)

MODALITY_BY_ID: dict[str, OmicsModalitySpec] = {spec.modality_id: spec for spec in OMICS_MODALITY_SPECS}

