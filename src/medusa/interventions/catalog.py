"""Canonical safety taxonomy, intervention hypothesis catalog, and Layers 3-4 / Gate G0-G5 specifications (Marco 6)."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from medusa.domain.catalog import DOMAIN_BY_ID
from medusa.domain.research_catalog import MECHANISMS
from medusa.physiology.atlas import ORGAN_BY_ID

INTEGRATION_RELEASE = "4.104.0-RI15"

MECHANISM_BY_CODE: dict[str, Any] = {m.code: m for m in MECHANISMS}
VALID_MECHANISM_CODES: frozenset[str] = frozenset(MECHANISM_BY_CODE)
VALID_ORGAN_IDS: frozenset[str] = frozenset(ORGAN_BY_ID)
VALID_DOMAIN_IDS: frozenset[str] = frozenset(DOMAIN_BY_ID)

INTERVENTION_HYPOTHESIS_MODULE_CODE = "intervention_hypothesis_registry"
VALIDATION_LAYERS_MODULE_CODE = "validation_layers_3_4_gate"

MARCO6_MODEL_VERSIONS: dict[str, dict[str, str]] = {
    INTERVENTION_HYPOTHESIS_MODULE_CODE: {
        "model_version_id": "MEDUSA-INTV-HYPOTHESIS-1.0.0",
        "model_name": "MEDUSA Etapa 13 Intervention Hypothesis & Safety Registry",
        "module_version": "1.0.0",
        "purpose": (
            "Research-only registry and counterfactual selectivity/safety screen for computational "
            "intervention hypotheses (non-prescriptive, zero clinical dosing authorization)."
        ),
    },
    VALIDATION_LAYERS_MODULE_CODE: {
        "model_version_id": "MEDUSA-VAL34-GATE-1.0.0",
        "model_name": "MEDUSA Etapa 14 Validation Layers 3-4 & G0-G5 Promotion Adjudicator",
        "module_version": "1.0.0",
        "purpose": (
            "Validation Layers 3-4 evaluator enforcing anti-leakage, protein/functional concordance "
            "beyond mRNA, external independent replication, and G0-G5 promotion gates."
        ),
    },
}


@dataclass(frozen=True)
class SafetyRiskDomainSpec:
    risk_code: str
    title: str
    description: str
    default_mandatory: bool = False


# Exact safety/durability risk taxonomy from docs/07_safety_governance.md
INTERVENTION_SAFETY_RISK_DOMAINS: tuple[SafetyRiskDomainSpec, ...] = (
    SafetyRiskDomainSpec(
        risk_code="loss_of_cell_identity",
        title="Loss of Cell Identity / Dedifferentiation Drift",
        description="Loss of differentiated lineage identity or specialized organotypic phenotype.",
        default_mandatory=True,
    ),
    SafetyRiskDomainSpec(
        risk_code="genomic_instability",
        title="Genomic Instability / Clonal Expansion",
        description="DNA damage accumulation, chromosomal aberrations, or selective advantage for pre-neoplastic clones.",
        default_mandatory=True,
    ),
    SafetyRiskDomainSpec(
        risk_code="tumorigenicity_abnormal_proliferation",
        title="Tumorigenicity / Abnormal Proliferation",
        description="Dysplastic hyperplasia, teratoma-like growth, or malignant transformation risk.",
        default_mandatory=True,
    ),
    SafetyRiskDomainSpec(
        risk_code="immune_reaction",
        title="Immune Reaction / Autoimmunity",
        description="Hyper-inflammation, cytokine release, allo-reactivity, or breakdown of self-tolerance.",
        default_mandatory=False,
    ),
    SafetyRiskDomainSpec(
        risk_code="fibrosis",
        title="Fibrosis / Maladaptive ECM Remodeling",
        description="Myofibroblast over-activation, pathological collagen crosslinking, or architectural scarring.",
        default_mandatory=False,
    ),
    SafetyRiskDomainSpec(
        risk_code="ectopic_tissue",
        title="Ectopic Differentiation or Tissue Architecture",
        description="Disorganized or heterotopic tissue formation outside intended anatomical niche.",
        default_mandatory=False,
    ),
    SafetyRiskDomainSpec(
        risk_code="arrhythmogenesis",
        title="Arrhythmogenesis / Electro-Mechanical Uncoupling",
        description="Cardiac conduction heterogeneity, pro-arrhythmic gap-junction mismatch, or autonomic instability.",
        default_mandatory=False,
    ),
    SafetyRiskDomainSpec(
        risk_code="organ_toxicity",
        title="Organ-Specific or Systemic Toxicity",
        description="Hepatotoxicity, nephrotoxicity, neurotoxicity, or narrow therapeutic index spillover.",
        default_mandatory=True,
    ),
    SafetyRiskDomainSpec(
        risk_code="impaired_barrier_or_vascular_integration",
        title="Impaired Vascular Integration or Barrier Integrity",
        description="Endothelial, alveolar, epithelial, or blood-tissue barrier disruption following perturbation.",
        default_mandatory=False,
    ),
    SafetyRiskDomainSpec(
        risk_code="transient_benefit",
        title="Transient Molecular Shift Without Functional Benefit",
        description="Biomarker/transcriptomic shift lacking durable tissue or organism-level functional improvement.",
        default_mandatory=True,
    ),
    SafetyRiskDomainSpec(
        risk_code="lack_of_durability",
        title="Relapse / Loss of Homeostasis Upon Withdrawal",
        description="Rapid rebound of dysfunction or adverse compensatory compensation after perturbation stops.",
        default_mandatory=True,
    ),
)

SAFETY_RISK_BY_CODE: dict[str, SafetyRiskDomainSpec] = {
    item.risk_code: item for item in INTERVENTION_SAFETY_RISK_DOMAINS
}
DEFAULT_MANDATORY_RISK_CODES: tuple[str, ...] = tuple(
    item.risk_code for item in INTERVENTION_SAFETY_RISK_DOMAINS if item.default_mandatory
)


@dataclass(frozen=True)
class InterventionModalitySpec:
    modality_code: str
    title: str
    description: str
    primary_mechanism_codes: tuple[str, ...]
    mandatory_risk_codes: tuple[str, ...]
    expected_pleiotropy_axes: tuple[str, ...]
    required_orthogonal_readouts: tuple[str, ...]
    known_negative_evidence_warnings: tuple[str, ...]


INTERVENTION_MODALITY_SPECS: tuple[InterventionModalitySpec, ...] = (
    InterventionModalitySpec(
        modality_code="metabolic_nutrient_modulation",
        title="Metabolic & Nutrient-Sensing Pathway Perturbation Hypothesis",
        description=(
            "Computational hypothesis testing modulation of insulin/IGF-1, mTORC1, AMPK, or autophagic "
            "recycling kinetics in synthetic preclinical or mechanistic models."
        ),
        primary_mechanism_codes=("AGE-06", "AGE-05", "AGE-04"),
        mandatory_risk_codes=("immune_reaction", "organ_toxicity", "transient_benefit", "lack_of_durability"),
        expected_pleiotropy_axes=("insulin_sensitivity_vs_lipids", "autophagy_vs_anabolic_repair"),
        required_orthogonal_readouts=("protein_abundance_or_activity", "physiological_functional_assay"),
        known_negative_evidence_warnings=(
            "Chronic mTOR/nutrient suppression exhibits context-dependent immunosuppression, dyslipidemia, "
            "and impaired anabolic wound repair in aged models.",
        ),
    ),
    InterventionModalitySpec(
        modality_code="senomorphic_or_senolytic_perturbation",
        title="Senescent-Cell Clearance or SASP Modulation Hypothesis",
        description=(
            "Computational hypothesis examining attenuation of pro-fibrotic SASP burden versus structural "
            "cell loss in barrier, endothelial, or slowly renewing tissues."
        ),
        primary_mechanism_codes=("AGE-08", "AGE-10", "AGE-11"),
        mandatory_risk_codes=(
            "impaired_barrier_or_vascular_integration",
            "fibrosis",
            "organ_toxicity",
            "transient_benefit",
        ),
        expected_pleiotropy_axes=("sasp_suppression_vs_senescent_endothelial_loss", "wound_healing_tradeoff"),
        required_orthogonal_readouts=("physiological_functional_assay", "histopathology_or_imaging"),
        known_negative_evidence_warnings=(
            "Senescent cells can sustain structural barrier integrity (e.g., hepatic sinusoids, endothelium); "
            "indiscriminate ablation risks fibrosis or vascular leak.",
        ),
    ),
    InterventionModalitySpec(
        modality_code="mitochondrial_biogenesis_and_qc_modulation",
        title="Mitochondrial Biogenesis, Mitophagy & Redox QC Hypothesis",
        description=(
            "Computational hypothesis examining bioenergetic reserve, mitophagic turnover, and ROS signaling "
            "balance across metabolically active organs."
        ),
        primary_mechanism_codes=("AGE-07", "AGE-05", "AGE-04"),
        mandatory_risk_codes=("arrhythmogenesis", "organ_toxicity", "transient_benefit", "lack_of_durability"),
        expected_pleiotropy_axes=("nad_or_oxidative_flux_vs_pro_proliferative_shift", "calcium_handling"),
        required_orthogonal_readouts=("protein_abundance_or_activity", "physiological_functional_assay"),
        known_negative_evidence_warnings=(
            "Transcriptional upregulation of mitochondrial genes does not guarantee coupled ATP reserve; "
            "mitochondrial ROS also acts as a physiological signal.",
        ),
    ),
    InterventionModalitySpec(
        modality_code="epigenetic_or_lineage_stability_modulation",
        title="Epigenetic Chromatin & Lineage-Preservation Perturbation Hypothesis",
        description=(
            "Computational hypothesis examining chromatin maintenance or partial fate-stability perturbations "
            "while enforcing strict lineage identity, genomic stability, and oncogenicity boundaries."
        ),
        primary_mechanism_codes=("AGE-03", "AGE-09", "AGE-01", "AGE-02"),
        mandatory_risk_codes=(
            "loss_of_cell_identity",
            "genomic_instability",
            "tumorigenicity_abnormal_proliferation",
            "ectopic_tissue",
            "lack_of_durability",
        ),
        expected_pleiotropy_axes=("chromatin_plasticity_vs_cell_identity_loss", "proliferation_vs_tumor_risk"),
        required_orthogonal_readouts=(
            "protein_abundance_or_activity",
            "histopathology_or_imaging",
            "physiological_functional_assay",
        ),
        known_negative_evidence_warnings=(
            "DNA methylation or chromatin age proxies can decouple from functional survival; continuous or "
            "uncontrolled dedifferentiation drives organ failure and teratoma/tumor formation.",
        ),
    ),
    InterventionModalitySpec(
        modality_code="ecm_remodeling_and_vascular_support",
        title="ECM Stiffness, Microvascular & Niche Integration Hypothesis",
        description=(
            "Computational hypothesis analyzing matrix crosslinking reversal, microvascular perfusion, and "
            "paracrine niche support across stiffened or fibrotic tissues."
        ),
        primary_mechanism_codes=("AGE-10", "AGE-09", "AGE-11"),
        mandatory_risk_codes=(
            "fibrosis",
            "impaired_barrier_or_vascular_integration",
            "ectopic_tissue",
            "lack_of_durability",
        ),
        expected_pleiotropy_axes=("matrix_degradation_vs_mechanical_integrity", "angiogenesis_vs_leak"),
        required_orthogonal_readouts=("physiological_functional_assay", "histopathology_or_imaging"),
        known_negative_evidence_warnings=(
            "Aggressive ECM proteolysis can destabilize tissue architecture, myocardium, or vascular "
            "walls without restoring functional parenchymal coupling.",
        ),
    ),
    InterventionModalitySpec(
        modality_code="neuro_endocrine_or_immune_axis_modulation",
        title="Inter-Organ Neuro-Endocrine & Immune Axis Homeostasis Hypothesis",
        description=(
            "Computational hypothesis evaluating coupled cardiorenal, hepato-muscular-endocrine, or "
            "gut-immune-brain signaling under compensatory feedback constraints."
        ),
        primary_mechanism_codes=("AGE-10", "AGE-11", "AGE-12", "AGE-06"),
        mandatory_risk_codes=("immune_reaction", "organ_toxicity", "arrhythmogenesis", "transient_benefit"),
        expected_pleiotropy_axes=("anti_inflammatory_dampening_vs_host_defense", "endocrine_counterregulation"),
        required_orthogonal_readouts=("protein_abundance_or_activity", "physiological_functional_assay"),
        known_negative_evidence_warnings=(
            "Systemic suppression of inflammatory or endocrine mediators frequently triggers compensatory "
            "feedback loops in downstream organs and increases opportunistic vulnerability.",
        ),
    ),
)

MODALITY_BY_CODE: dict[str, InterventionModalitySpec] = {
    spec.modality_code: spec for spec in INTERVENTION_MODALITY_SPECS
}

FORBIDDEN_CLAIM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "prohibited_therapeutic_prescribing_claim",
        re.compile(r"\b(prescrib\w*|clinical\s+protocol|human\s+dosing|therap(?:y|eutic)\s+recomm\w*)\b", re.I),
    ),
    (
        "prohibited_rejuvenation_claim",
        re.compile(
            r"\b(systemic\s+rejuvenation|rejuvenate\s+humans?|reverse\s+biological\s+age\s+in\s+humans?|"
            r"universal\s+aging\s+cure|anti-?aging\s+cure)\b",
            re.I,
        ),
    ),
    (
        "prohibited_safety_clearance_claim",
        re.compile(r"\b(safe\s+for\s+human\s+use|approved\s+for\s+clinical|clinically\s+validated)\b", re.I),
    ),
)

FOUR_VALIDATION_LAYERS: tuple[dict[str, str], ...] = (
    {
        "layer_id": "layer_1_mathematical_numerical",
        "title": "Layer 1: Mathematical, Numerical & Deterministic Verification",
        "requirement": "Mass/rate sign invariants, bounded trajectories, convergence, and reproducible SHA-256 digests.",
    },
    {
        "layer_id": "layer_2_simulation_calibration",
        "title": "Layer 2: Controlled Simulation Parameter Recovery & Uncertainty Coverage",
        "requirement": "Synthetic perturbation recovery, sensitivity screening, and uncertainty bounds tagged simulation_only.",
    },
    {
        "layer_id": "layer_3_internal_anti_leakage",
        "title": "Layer 3: Internal Predictive Validation & Anti-Leakage",
        "requirement": "Split by participant/study (never repeated rows), training-only fit, residuals, OOD & failure modes.",
    },
    {
        "layer_id": "layer_4_external_biological_replication",
        "title": "Layer 4: Orthogonal Protein/Functional Concordance & External Independent Replication",
        "requirement": (
            "Concordance with experimental protein/functional measures beyond mRNA plus independent cohort/lab "
            "replication in compatible species/tissue context."
        ),
    },
)

PROMOTION_GATE_SPECS: tuple[dict[str, str], ...] = (
    {"gate": "G0", "name": "Scope", "criterion": "Scientific question, estimand, population/model, and bounds pre-declared."},
    {"gate": "G1", "name": "Data Integrity", "criterion": "Provenance, canonical units, hashes, and permissions verified."},
    {"gate": "G2", "name": "Computational & Analytical Validity (Layers 1-2)", "criterion": "Unit/integration tests, determinism, sensitivity, and simulation bounds verified."},
    {"gate": "G3", "name": "Internal Model Validity (Layer 3)", "criterion": "Calibration, pre-specified metrics, residual/failure analysis, zero data leakage."},
    {"gate": "G4", "name": "External & Biological Validity (Layer 4)", "criterion": "Experimental protein/functional concordance + independent external dataset/lab replication."},
    {"gate": "G5", "name": "Utility, Safety & Regulatory Compliance", "criterion": "Risk/benefit evaluation plus ethical/regulatory (e.g., ANVISA RDC 657/2022 SaMD) approvals; always blocked in research release."},
)

ORTHOGONAL_FUNCTIONAL_READOUT_TYPES: frozenset[str] = frozenset({
    "protein_abundance_or_activity",
    "physiological_functional_assay",
    "histopathology_or_imaging",
    "survival_or_resilience_endpoint",
})

NON_ORTHOGONAL_PROXY_TYPES: frozenset[str] = frozenset({
    "mrna_only_proxy",
    "simulated_proxy_only",
})

