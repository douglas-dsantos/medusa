"""Marco 5 / Etapas 10-12: 4-Layer Quantitative Specifications for Tissue, 8 Organs, and Inter-Organ Axes."""

from __future__ import annotations

from typing import Any

from medusa.biology.common import BiologicalContext, EvidenceRecord
from medusa.cellular.core import FourLayerModuleSpec
from medusa.physiology.atlas import ORGAN_BY_CODE


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _bounded_rate(state_val: float, plus_rate: float, minus_rate: float) -> float:
    """Smooth damping near [0, 1] bounds so normalized compartment proxies remain physical."""
    return plus_rate * max(0.0, 1.0 - state_val) - minus_rate * max(0.0, state_val)


# ---------------------------------------------------------------------------
# Etapa 10: Tissue Microenvironment & Extracellular Matrix (ECM) Model
# ---------------------------------------------------------------------------

def _tissue_rhs(state: dict[str, float], params: dict[str, float], inputs: dict[str, float]) -> dict[str, float]:
    fp = _clamp01(state["functional_parenchyma"])
    ecm = _clamp01(state["ecm_stiffness_crosslink"])
    vasc = _clamp01(state["vascular_perfusion"])
    sasp = _clamp01(state["paracrine_sasp_burden"])
    scar = _clamp01(state["fibrotic_scar"])

    hypoxia = max(0.0, 0.85 - vasc)
    sasp_prod = params["k_sasp_drive"] * (0.65 * inputs["inflammatory_sasp_drive"] + 0.35 * hypoxia)
    sasp_clear = params["k_sasp_clear"] * (0.45 + 0.55 * inputs["matrix_turnover_clearance"]) * vasc
    d_sasp = _bounded_rate(sasp, sasp_prod, sasp_clear)

    ecm_stiff_in = params["k_ecm_crosslink"] * (0.55 * sasp + 0.45 * inputs["mechanical_strain_load"])
    ecm_remodel = params["k_ecm_turnover"] * inputs["matrix_turnover_clearance"] * vasc
    d_ecm = _bounded_rate(ecm, ecm_stiff_in, ecm_remodel)

    scar_in = params["k_fibrosis_dep"] * ecm * (0.4 + 0.6 * sasp)
    scar_clear = params["k_fibrosis_res"] * inputs["matrix_turnover_clearance"] * (1.0 - 0.6 * ecm)
    d_scar = _bounded_rate(scar, scar_in, scar_clear)

    vasc_support = params["k_angio_repair"] * inputs["angiogenic_support"] * (1.0 - 0.65 * scar)
    vasc_loss = params["k_vasc_damage"] * (0.55 * sasp + 0.45 * ecm)
    d_vasc = _bounded_rate(vasc, vasc_support, vasc_loss)

    matrix_permissiveness = max(0.05, 1.0 - 0.55 * ecm - 0.70 * scar)
    fp_gain = params["k_parenchyma_support"] * vasc * matrix_permissiveness
    fp_loss = params["k_parenchyma_injury"] * (0.50 * sasp + 0.30 * scar + 0.20 * hypoxia)
    d_fp = _bounded_rate(fp, fp_gain, fp_loss)

    return {
        "functional_parenchyma": d_fp,
        "ecm_stiffness_crosslink": d_ecm,
        "vascular_perfusion": d_vasc,
        "paracrine_sasp_burden": d_sasp,
        "fibrotic_scar": d_scar,
    }


def _tissue_conservation(
    trajectory: list[dict[str, float]],
    params: dict[str, float],
    inputs: dict[str, float],
) -> dict[str, Any]:
    start = trajectory[0]
    end = trajectory[-1]
    matrix_burden = 0.5 * end["ecm_stiffness_crosslink"] + 0.5 * end["fibrotic_scar"]
    niche_block = matrix_burden > 0.38 or end["paracrine_sasp_burden"] > 0.45
    return {
        "functional_parenchyma_delta": round(end["functional_parenchyma"] - start["functional_parenchyma"], 6),
        "ecm_stiffness_delta": round(end["ecm_stiffness_crosslink"] - start["ecm_stiffness_crosslink"], 6),
        "vascular_perfusion_delta": round(end["vascular_perfusion"] - start["vascular_perfusion"], 6),
        "fibrotic_scar_delta": round(end["fibrotic_scar"] - start["fibrotic_scar"], 6),
        "matrix_barrier_burden": round(matrix_burden, 6),
        "microenvironment_hostility_flag": niche_block,
        "atala_regeneration_warning": (
            "Cell survival without compliant ECM and vascular perfusion cannot restore parenchymal function."
            if niche_block
            else "Simulated microenvironment proxies within exploratory homeostasis bounds (uncalibrated)."
        ),
    }


def _eval_tissue_layer3(
    qc: dict[str, Any],
    trajectory: list[dict[str, float]],
    context: BiologicalContext,
    evidence_records: list[EvidenceRecord],
    claims: list[str],
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    final = trajectory[-1]
    claims_text = " ".join(claims).lower()

    if not qc.get("stiffness_or_crosslinking_measured", True) or qc.get("ecm_quantification_mode") == "mrna_ecm_signature_only":
        blockers.append("ecm_mechanical_crosslinking_cannot_be_inferred_from_mrna_only")
    if not qc.get("vascular_perfusion_measured", True):
        warnings.append("microvascular_perfusion_not_measured_hypoxic_niche_uncertain")
    if not qc.get("cell_composition_deconvolved", True):
        blockers.append("uncorrected_tissue_cell_composition_confounding")
    if not qc.get("host_safety_biocompatibility_checked", True):
        blockers.append("host_safety_fibrosis_and_biocompatibility_monitoring_required_per_atala")

    claims_regen = bool(qc.get("claims_tissue_regeneration_from_molecular_or_cell_survival_only", False))
    if claims_regen or (("regenerat" in claims_text or "recover" in claims_text) and not qc.get("functional_tissue_assay_performed", True)):
        blockers.append("molecular_or_cell_survival_cannot_establish_tissue_regeneration")
    elif not qc.get("functional_tissue_assay_performed", True):
        warnings.append("functional_tissue_assay_absent_structural_or_molecular_only")

    if final["fibrotic_scar"] > 0.40:
        warnings.append("simulated_fibrotic_scar_threshold_exceeded")

    return {
        "blockers": blockers,
        "warnings": warnings,
        "mechanism_specific_assessment": {
            "ecm_quantification_mode": qc.get("ecm_quantification_mode"),
            "molecular_change_equals_functional_recovery_blocked": True,
            "cell_survival_equals_tissue_regeneration_blocked": True,
            "ext_age_01_candidate_ecm_status": "tracked_outside_canonical_12_hallmarks",
            "atala_niche_requirements_met": not blockers,
        },
    }


TISSUE_MICROENV_SPEC = FourLayerModuleSpec(
    module_code="tissue_microenvironment",
    endpoint="/biology/physiology/tissue/run",
    module_version="5.0.0-M5",
    model_version_id="MOD-TISSUE-MICROENV-M5",
    model_name="Tissue Microenvironment, ECM Stiffness & Perfusion Dynamics",
    mechanism_codes=("AGE-08", "AGE-10", "AGE-11"),
    default_domain_ids=("DOM-009", "DOM-003", "DOM-011", "DOM-010", "DOM-012"),
    title="Tissue Microenvironment, ECM Crosslinking, Vascular Perfusion & SASP Niche (Etapa 10)",
    description=(
        "Simulates coupled tissue-scale interactions across functional parenchyma, ECM stiffness/crosslinking "
        "(EXT-AGE-01 candidate), microvascular perfusion, paracrine SASP, and fibrotic scar deposition."
    ),
    literature_basis="Atala et al. (2019) cell-ECM-vascular niche; Lopez-Otin et al. (2023); SYS-01 barrier integrity.",
    compartments=("parenchyma", "ecm_scaffold", "microvasculature", "interstitial_niche"),
    structural_nodes=(
        {"node_id": "parenchyma", "role": "functional_tissue_cells"},
        {"node_id": "ecm_scaffold", "role": "collagen_elastin_crosslink_matrix"},
        {"node_id": "microvasculature", "role": "capillary_o2_nutrient_exchange"},
        {"node_id": "interstitial_niche", "role": "sasp_and_immune_stromal_signaling"},
    ),
    structural_edges=(
        {"source": "interstitial_niche", "target": "ecm_scaffold", "relation": "candidate_sasp_stiffening"},
        {"source": "ecm_scaffold", "target": "microvasculature", "relation": "candidate_capillary_compression"},
        {"source": "microvasculature", "target": "parenchyma", "relation": "candidate_perfusion_support"},
        {"source": "ecm_scaffold", "target": "parenchyma", "relation": "candidate_mechanotransduction_constraint"},
    ),
    state_names=(
        "functional_parenchyma",
        "ecm_stiffness_crosslink",
        "vascular_perfusion",
        "paracrine_sasp_burden",
        "fibrotic_scar",
    ),
    state_units={
        "functional_parenchyma": "normalized_fraction",
        "ecm_stiffness_crosslink": "normalized_fraction",
        "vascular_perfusion": "normalized_fraction",
        "paracrine_sasp_burden": "normalized_fraction",
        "fibrotic_scar": "normalized_fraction",
    },
    state_bounds={
        "functional_parenchyma": (0.0, 1.0),
        "ecm_stiffness_crosslink": (0.0, 1.0),
        "vascular_perfusion": (0.0, 1.0),
        "paracrine_sasp_burden": (0.0, 1.0),
        "fibrotic_scar": (0.0, 1.0),
    },
    default_initial={
        "functional_parenchyma": 0.78,
        "ecm_stiffness_crosslink": 0.22,
        "vascular_perfusion": 0.80,
        "paracrine_sasp_burden": 0.16,
        "fibrotic_scar": 0.10,
    },
    default_parameters={
        "k_sasp_drive": 0.55,
        "k_sasp_clear": 0.45,
        "k_ecm_crosslink": 0.42,
        "k_ecm_turnover": 0.38,
        "k_fibrosis_dep": 0.28,
        "k_fibrosis_res": 0.18,
        "k_angio_repair": 0.50,
        "k_vasc_damage": 0.40,
        "k_parenchyma_support": 0.45,
        "k_parenchyma_injury": 0.48,
    },
    parameter_bounds={
        "k_sasp_drive": (0.01, 3.0),
        "k_sasp_clear": (0.01, 3.0),
        "k_ecm_crosslink": (0.01, 3.0),
        "k_ecm_turnover": (0.01, 3.0),
        "k_fibrosis_dep": (0.01, 3.0),
        "k_fibrosis_res": (0.01, 3.0),
        "k_angio_repair": (0.01, 3.0),
        "k_vasc_damage": (0.01, 3.0),
        "k_parenchyma_support": (0.01, 3.0),
        "k_parenchyma_injury": (0.01, 3.0),
    },
    default_inputs={
        "mechanical_strain_load": 0.30,
        "inflammatory_sasp_drive": 0.25,
        "angiogenic_support": 0.60,
        "matrix_turnover_clearance": 0.55,
    },
    input_bounds={
        "mechanical_strain_load": (0.0, 1.0),
        "inflammatory_sasp_drive": (0.0, 1.0),
        "angiogenic_support": (0.0, 1.0),
        "matrix_turnover_clearance": (0.0, 1.0),
    },
    rhs_fn=_tissue_rhs,
    conservation_fn=_tissue_conservation,
    mechanistic_template={
        "time_unit": "time",
        "states": [
            {"name": "P_healthy", "unit": "a.u.", "description": "Functional parenchymal tissue pool"},
            {"name": "P_stressed", "unit": "a.u.", "description": "Hypoxic/SASP-stressed parenchyma"},
            {"name": "ECM_crosslinked", "unit": "a.u.", "description": "Crosslinked stiffened extracellular matrix"},
        ],
        "parameters": [
            {"name": "k_stress", "unit": "1/time", "default_value": 0.35, "lower_bound": 0.01, "upper_bound": 3.0},
            {"name": "k_repair", "unit": "1/time", "default_value": 0.45, "lower_bound": 0.01, "upper_bound": 3.0},
            {"name": "k_crosslink", "unit": "1/time", "default_value": 0.22, "lower_bound": 0.01, "upper_bound": 3.0},
        ],
        "reactions": [
            {
                "reaction_id": "parenchymal_niche_stress",
                "rate_parameter": "k_stress",
                "reactants": {"P_healthy": 1},
                "stoichiometry": {"P_healthy": -1, "P_stressed": 1},
            },
            {
                "reaction_id": "microvascular_niche_recovery",
                "rate_parameter": "k_repair",
                "reactants": {"P_stressed": 1},
                "stoichiometry": {"P_stressed": -1, "P_healthy": 1},
            },
            {
                "reaction_id": "ecm_crosslink_scarring",
                "rate_parameter": "k_crosslink",
                "reactants": {"P_stressed": 1},
                "stoichiometry": {"P_stressed": -1, "ECM_crosslinked": 1},
            },
        ],
        "reference_notes": "Mass-action SBML/CellML backbone for tissue parenchyma-ECM stress remodeling.",
    },
    layer3_evaluator=_eval_tissue_layer3,
    required_calibration_data=(
        "Tissue rheology / AFM or second-harmonic generation collagen crosslinking",
        "Microvascular perfusion imaging or tissue PO2 probe",
        "Direct organotypic/in-vivo tissue functional assay and histological host safety evaluation",
    ),
    calibration_block_reason="Tissue microenvironment parameters remain uncalibrated pending rheological, perfusion, and functional tissue validation.",
    source_files=("atlas.py", "contracts.py", "core.py", "modules.py"),
)


# ---------------------------------------------------------------------------
# Etapa 11: 8-Organ Physiological Modules (Shared Compartmental/Homeostatic ODE Factory)
# ---------------------------------------------------------------------------

_ORGAN_DEFS: tuple[dict[str, Any], ...] = (
    {
        "organ_code": "brain",
        "states": (
            "neural_functional_reserve",
            "bbb_neurovascular_integrity",
            "synaptic_metabolic_supply",
            "microglial_reactive_load",
            "homeostatic_autoregulation",
        ),
        "defaults": (0.82, 0.85, 0.80, 0.14, 0.25),
        "compartments": ("neuronal_cortex", "neurovascular_bbb", "microglial_niche", "hypothalamic_autoregulator"),
        "param_scale": (0.48, 0.42, 0.30, 0.65, 0.28),
        "sbml_states": ("N_reserve", "N_strained", "G_reactive"),
        "sbml_rates": (0.30, 0.42, 0.20),
    },
    {
        "organ_code": "heart",
        "states": (
            "contractile_ejection_reserve",
            "electrical_conduction_stability",
            "myocardial_bioenergetics",
            "myocardial_fibrosis_load",
            "baroreflex_chronotropic_drive",
        ),
        "defaults": (0.84, 0.88, 0.82, 0.12, 0.28),
        "compartments": ("ventricular_myocardium", "conduction_pacemaker", "coronary_microbed", "baroreceptor_arc"),
        "param_scale": (0.50, 0.46, 0.34, 0.72, 0.35),
        "sbml_states": ("C_myocardium", "C_strained", "F_fibrotic"),
        "sbml_rates": (0.34, 0.45, 0.22),
    },
    {
        "organ_code": "liver",
        "states": (
            "metabolic_clearance_capacity",
            "sinusoidal_endothelial_fenestration",
            "hepatocyte_parenchymal_reserve",
            "fibrotic_stellate_activation",
            "systemic_endocrine_buffer",
        ),
        "defaults": (0.85, 0.84, 0.86, 0.12, 0.24),
        "compartments": ("hepatic_lobule", "sinusoidal_lsec", "space_of_disse", "biliary_portal_axis"),
        "param_scale": (0.58, 0.40, 0.32, 0.60, 0.24),
        "sbml_states": ("H_parenchyma", "H_steatotic", "S_fibrotic"),
        "sbml_rates": (0.32, 0.50, 0.20),
    },
    {
        "organ_code": "muscle",
        "states": (
            "contractile_force_capacity",
            "myofiber_structural_mass",
            "mitochondrial_oxidative_capacity",
            "sat_niche_inflammatory_tone",
            "neuromuscular_activation_drive",
        ),
        "defaults": (0.80, 0.82, 0.78, 0.16, 0.30),
        "compartments": ("myofiber_sarcomere", "mitochondrial_reticulum", "epimysium_endomysium_ecm", "satellite_cell_niche"),
        "param_scale": (0.54, 0.44, 0.32, 0.68, 0.26),
        "sbml_states": ("M_fiber", "M_fatigued", "I_niche"),
        "sbml_rates": (0.36, 0.48, 0.24),
    },
    {
        "organ_code": "lungs",
        "states": (
            "alveolar_diffusion_capacity",
            "surfactant_compliance_reserve",
            "mucociliary_barrier_clearance",
            "parenchymal_elastin_degradation",
            "ventilatory_chemoreflex_drive",
        ),
        "defaults": (0.84, 0.85, 0.82, 0.13, 0.26),
        "compartments": ("conducting_bronchioles", "alveolar_epithelium", "capillary_membrane", "chemoreflex_control"),
        "param_scale": (0.46, 0.44, 0.34, 0.70, 0.30),
        "sbml_states": ("A_alveolar", "A_injured", "E_elastolysis"),
        "sbml_rates": (0.33, 0.44, 0.21),
    },
    {
        "organ_code": "kidneys",
        "states": (
            "glomerular_filtration_reserve",
            "nephron_structural_integrity",
            "tubular_reabsorption_transport",
            "interstitial_fibrosis_load",
            "raas_compensatory_drive",
        ),
        "defaults": (0.83, 0.84, 0.82, 0.14, 0.28),
        "compartments": ("cortical_glomerulus", "proximal_tubule", "medullary_interstitium", "jga_raas_loop"),
        "param_scale": (0.42, 0.45, 0.36, 0.78, 0.38),
        "sbml_states": ("K_nephron", "K_hyperfiltrating", "K_sclerotic"),
        "sbml_rates": (0.35, 0.40, 0.26),
    },
    {
        "organ_code": "endocrine",
        "states": (
            "beta_islet_insulin_reserve",
            "peripheral_hormone_sensitivity",
            "hpa_hpt_feedback_gain",
            "endocrine_desensitization_load",
            "circadian_neuroendocrine_sync",
        ),
        "defaults": (0.82, 0.80, 0.82, 0.16, 0.32),
        "compartments": ("hypothalamic_pituitary", "pancreatic_islets", "thyroid_adrenal_glands", "peripheral_receptors"),
        "param_scale": (0.50, 0.42, 0.30, 0.72, 0.30),
        "sbml_states": ("E_sensitive", "E_compensated", "E_desensitized"),
        "sbml_rates": (0.34, 0.46, 0.22),
    },
    {
        "organ_code": "immune",
        "states": (
            "adaptive_surveillance_repertoire",
            "mucosal_barrier_containment",
            "thymic_naive_t_output",
            "innate_baseline_inflammaging",
            "hematopoietic_clonal_skew",
        ),
        "defaults": (0.80, 0.84, 0.72, 0.18, 0.22),
        "compartments": ("bone_marrow_hsc", "thymic_stroma", "spleen_lymph_nodes", "mucosal_galt_balt"),
        "param_scale": (0.45, 0.46, 0.35, 0.64, 0.32),
        "sbml_states": ("I_balanced", "I_exhausted", "I_inflammaging"),
        "sbml_rates": (0.36, 0.42, 0.25),
    },
)


def _build_organ_spec(cfg: dict[str, Any]) -> FourLayerModuleSpec:
    entry = ORGAN_BY_CODE[cfg["organ_code"]]
    f_name, s_name, m_name, d_name, h_name = cfg["states"]
    f0, s0, m0, d0, h0 = cfg["defaults"]
    k_rep, k_dam, k_rem, k_cg, k_cc = cfg["param_scale"]
    s_a, s_b, s_c = cfg["sbml_states"]
    r_stress, r_recover, r_remodel = cfg["sbml_rates"]

    def rhs_fn(state: dict[str, float], params: dict[str, float], inputs: dict[str, float]) -> dict[str, float]:
        f_val = _clamp01(state[f_name])
        s_val = _clamp01(state[s_name])
        m_val = _clamp01(state[m_name])
        d_val = _clamp01(state[d_name])
        h_val = _clamp01(state[h_name])

        stress = inputs["metabolic_stress_load"]
        inflam = inputs["inflammatory_injury_drive"]
        vasc = inputs["vascular_nutrient_supply"]
        gain = inputs["compensatory_gain"]
        repair = inputs["reparative_support"]

        # Metabolic/bioenergetic supply supports structural and functional maintenance
        d_m = _bounded_rate(
            m_val,
            params["k_repair"] * (0.60 * vasc + 0.40 * repair) * (1.0 - 0.35 * d_val),
            params["k_damage"] * (0.55 * stress + 0.45 * inflam),
        )
        # Remodeling / fibrotic / inflammatory load rises under chronic injury & high compensatory strain (Guyton)
        d_d = _bounded_rate(
            d_val,
            params["k_remodel"] * (0.45 * inflam + 0.30 * stress) + params["k_comp_cost"] * h_val,
            0.38 * params["k_repair"] * repair * vasc,
        )
        # Homeostatic compensation activates in response to deficit (1 - F) and dampens slowly when restored
        h_drive = params["k_comp_gain"] * gain * max(0.0, 1.0 - 0.65 * f_val)
        h_relax = 0.35 * (0.4 + 0.6 * f_val)
        d_h = _bounded_rate(h_val, h_drive, h_relax)

        # Structural / barrier integrity erodes under remodeling & excessive unbuffered compensation
        d_s = _bounded_rate(
            s_val,
            params["k_repair"] * (0.55 * repair + 0.45 * m_val) * (1.0 - 0.4 * d_val),
            params["k_damage"] * (0.55 * d_val + 0.45 * inflam) + 0.35 * params["k_comp_cost"] * h_val,
        )
        # Intrinsic functional reserve integrates structure + metabolism vs damage load
        d_f = _bounded_rate(
            f_val,
            params["k_repair"] * (0.45 * s_val + 0.35 * m_val + 0.20 * repair) * (1.0 - 0.45 * d_val),
            params["k_damage"] * (0.50 * d_val + 0.30 * stress + 0.20 * inflam),
        )

        return {f_name: d_f, s_name: d_s, m_name: d_m, d_name: d_d, h_name: d_h}

    def conservation_fn(
        trajectory: list[dict[str, float]],
        params: dict[str, float],
        inputs: dict[str, float],
    ) -> dict[str, Any]:
        start = trajectory[0]
        end = trajectory[-1]
        intrinsic_f = end[f_name]
        h_drive = end[h_name]
        apparent_compensated_output = _clamp01(intrinsic_f + 0.30 * h_drive * (1.0 - end[d_name] * 0.4))
        masking_gap = max(0.0, apparent_compensated_output - intrinsic_f)
        masking_warning = masking_gap > 0.08 or (h_drive > 0.45 and end[d_name] > 0.28)
        return {
            "organ_id": entry.organ_id,
            "intrinsic_reserve_delta": round(intrinsic_f - start[f_name], 6),
            "structural_integrity_delta": round(end[s_name] - start[s_name], 6),
            "remodeling_burden_delta": round(end[d_name] - start[d_name], 6),
            "compensated_apparent_output_proxy": round(apparent_compensated_output, 6),
            "compensatory_masking_gap": round(masking_gap, 6),
            "compensatory_masking_detected": masking_warning,
            "guyton_compensation_note": (
                f"{entry.compensatory_masking_risk}" if masking_warning else "No severe compensatory masking detected in synthetic run."
            ),
        }

    def layer3_evaluator(
        qc: dict[str, Any],
        trajectory: list[dict[str, float]],
        context: BiologicalContext,
        evidence_records: list[EvidenceRecord],
        claims: list[str],
    ) -> dict[str, Any]:
        blockers: list[str] = []
        warnings: list[str] = []
        claims_text = " ".join(claims).lower()

        if qc.get("claims_organ_biological_age_or_score", False) or any(
            kw in claims_text for kw in ("organ age", "biological age", "rejuvenation", "age score")
        ):
            blockers.append("organ_biological_age_or_score_claims_blocked")

        if qc.get("functional_assay_type") == "molecular_transcriptomic_proxy_only" or qc.get(
            "claims_functional_recovery_without_functional_assay", False
        ):
            blockers.append("molecular_change_cannot_establish_organ_functional_recovery")

        if not qc.get("longitudinal_perturbation_present", False):
            warnings.append("static_or_single_horizon_only_resilience_R_not_identifiable")
            if "resilien" in claims_text or "reserve" in claims_text:
                blockers.append("resilience_R_requires_longitudinal_or_perturbation_protocol")

        if not qc.get("homeostatic_compensators_measured", True):
            warnings.append("homeostatic_compensators_unmeasured_masking_risk")
            if trajectory[-1][h_name] > 0.40:
                blockers.append("high_simulated_compensation_requires_direct_compensator_measurement")

        if not qc.get("off_target_safety_checked", True):
            blockers.append(f"organ_safety_monitoring_required:{','.join(entry.safety_risk_focus)}")

        return {
            "blockers": blockers,
            "warnings": warnings,
            "mechanism_specific_assessment": {
                "organ_id": entry.organ_id,
                "functional_assay_type": qc.get("functional_assay_type"),
                "longitudinal_perturbation_present": bool(qc.get("longitudinal_perturbation_present", False)),
                "organ_age_or_composite_score_blocked": True,
                "safety_risk_focus": list(entry.safety_risk_focus),
            },
        }

    nodes = tuple({"node_id": comp, "role": "organ_compartment"} for comp in cfg["compartments"])
    edges = tuple(
        {
            "source": cfg["compartments"][idx],
            "target": cfg["compartments"][(idx + 1) % len(cfg["compartments"])],
            "relation": "candidate_physiological_coupling",
        }
        for idx in range(len(cfg["compartments"]))
    )

    return FourLayerModuleSpec(
        module_code=entry.module_code,
        endpoint=f"/biology/physiology/organs/{entry.organ_code}/run",
        module_version="5.0.0-M5",
        model_version_id=f"MOD-{entry.organ_id}-M5",
        model_name=f"{entry.name} Physiological Compartmental & Reserve Model",
        mechanism_codes=tuple(c for c in entry.hallmark_codes if c.startswith("AGE-")),
        default_domain_ids=entry.primary_domain_ids,
        title=f"{entry.name} — Quantitative Research Model (Etapa 11)",
        description=entry.physiological_focus,
        literature_basis=f"Hall & Hall (Guyton 15th ed.); McDonald (2019); DomainState(t) {entry.organ_id}.",
        compartments=cfg["compartments"],
        structural_nodes=nodes,
        structural_edges=edges,
        state_names=cfg["states"],
        state_units={name: "normalized_fraction" for name in cfg["states"]},
        state_bounds={name: (0.0, 1.0) for name in cfg["states"]},
        default_initial={name: val for name, val in zip(cfg["states"], cfg["defaults"])},
        default_parameters={
            "k_repair": k_rep,
            "k_damage": k_dam,
            "k_remodel": k_rem,
            "k_comp_gain": k_cg,
            "k_comp_cost": k_cc,
        },
        parameter_bounds={
            "k_repair": (0.01, 3.0),
            "k_damage": (0.01, 3.0),
            "k_remodel": (0.01, 3.0),
            "k_comp_gain": (0.01, 3.0),
            "k_comp_cost": (0.01, 3.0),
        },
        default_inputs={
            "metabolic_stress_load": 0.25,
            "inflammatory_injury_drive": 0.20,
            "vascular_nutrient_supply": 0.80,
            "compensatory_gain": 0.60,
            "reparative_support": 0.55,
        },
        input_bounds={
            "metabolic_stress_load": (0.0, 1.0),
            "inflammatory_injury_drive": (0.0, 1.0),
            "vascular_nutrient_supply": (0.0, 1.0),
            "compensatory_gain": (0.0, 1.0),
            "reparative_support": (0.0, 1.0),
        },
        rhs_fn=rhs_fn,
        conservation_fn=conservation_fn,
        mechanistic_template={
            "time_unit": "time",
            "states": [
                {"name": s_a, "unit": "a.u.", "description": f"{entry.organ_code} healthy functional reserve pool"},
                {"name": s_b, "unit": "a.u.", "description": f"{entry.organ_code} compensated/strained pool"},
                {"name": s_c, "unit": "a.u.", "description": f"{entry.organ_code} remodeled/fibrotic burden pool"},
            ],
            "parameters": [
                {"name": "k_stress", "unit": "1/time", "default_value": r_stress, "lower_bound": 0.01, "upper_bound": 3.0},
                {"name": "k_recover", "unit": "1/time", "default_value": r_recover, "lower_bound": 0.01, "upper_bound": 3.0},
                {"name": "k_remodel", "unit": "1/time", "default_value": r_remodel, "lower_bound": 0.01, "upper_bound": 3.0},
            ],
            "reactions": [
                {
                    "reaction_id": f"{entry.organ_code}_reserve_strain",
                    "rate_parameter": "k_stress",
                    "reactants": {s_a: 1},
                    "stoichiometry": {s_a: -1, s_b: 1},
                },
                {
                    "reaction_id": f"{entry.organ_code}_homeostatic_recovery",
                    "rate_parameter": "k_recover",
                    "reactants": {s_b: 1},
                    "stoichiometry": {s_b: -1, s_a: 1},
                },
                {
                    "reaction_id": f"{entry.organ_code}_chronic_remodeling",
                    "rate_parameter": "k_remodel",
                    "reactants": {s_b: 1},
                    "stoichiometry": {s_b: -1, s_c: 1},
                },
            ],
            "reference_notes": f"SBML L3V2 / CellML 2.0 mass-action skeletal model for {entry.organ_id}.",
        },
        layer3_evaluator=layer3_evaluator,
        required_calibration_data=(
            f"Longitudinal direct physiological functional assay for {entry.name}",
            f"Homeostatic compensator panel matching {entry.compensatory_masking_risk}",
            f"Safety endpoint tracking ({', '.join(entry.safety_risk_focus)})",
        ),
        calibration_block_reason=f"{entry.organ_id} physiological parameters remain uncalibrated pending longitudinal organ-specific experimental/clinical cohorts.",
        source_files=("atlas.py", "contracts.py", "core.py", "modules.py"),
    )


ORGAN_MODULES: tuple[FourLayerModuleSpec, ...] = tuple(_build_organ_spec(cfg) for cfg in _ORGAN_DEFS)
ORGAN_MODULE_BY_CODE: dict[str, FourLayerModuleSpec] = {
    entry.organ_code: next(m for m in ORGAN_MODULES if m.module_code == entry.module_code)
    for entry in (ORGAN_BY_CODE[cfg["organ_code"]] for cfg in _ORGAN_DEFS)
}


# ---------------------------------------------------------------------------
# Etapa 12: Inter-Organ Communication & Systemic Tradeoff Axes
# ---------------------------------------------------------------------------

_AXIS_DEFS: tuple[dict[str, Any], ...] = (
    {
        "axis_code": "cardiorenal",
        "module_code": "interorgan_cardiorenal",
        "title": "Cardio-Renal Hemodynamic & RAAS Feedback Axis",
        "organs": ("ORG-HEART", "ORG-KIDNEYS"),
        "domain_ids": ("DOM-002", "DOM-003", "DOM-006"),
        "mediators": ("arterial_perfusion_pressure", "raas_angiotensin_ii", "natriuretic_peptides"),
        "states": ("heart_pump_reserve", "kidney_filtration_reserve", "raas_mediator_flux", "natriuretic_counterbalance", "systemic_vascular_strain"),
        "defaults": (0.82, 0.80, 0.24, 0.55, 0.20),
        "description": "Couples cardiac perfusion output with renal pressure-natriuresis and RAAS feedback, exposing cardiorenal tradeoffs.",
    },
    {
        "axis_code": "liver_muscle_endocrine",
        "module_code": "interorgan_liver_muscle_endocrine",
        "title": "Hepato-Myo-Endocrine Substrate, Insulin & Myokine Axis",
        "organs": ("ORG-LIVER", "ORG-MUSCLE", "ORG-ENDOCRINE"),
        "domain_ids": ("DOM-005", "DOM-009", "DOM-007", "DOM-013"),
        "mediators": ("glucose_lactate_flux", "insulin_glucagon_ratio", "fgf21_myokine_signaling"),
        "states": ("hepatic_metabolic_reserve", "muscle_glucose_sink_reserve", "insulin_myokine_flux", "islet_feedback_gain", "systemic_lipotoxic_strain"),
        "defaults": (0.83, 0.80, 0.30, 0.65, 0.18),
        "description": "Couples hepatic gluconeogenesis/clearance, skeletal muscle glucose sink, and pancreatic islet secretory reserve.",
    },
    {
        "axis_code": "gut_immune_brain",
        "module_code": "interorgan_gut_immune_brain",
        "title": "Gut Barrier-Immune-Neurovascular (BBB) Inflammatory Axis",
        "organs": ("ORG-IMMUNE", "ORG-BRAIN"),
        "domain_ids": ("DOM-008", "DOM-012", "DOM-016", "DOM-001"),
        "mediators": ("barrier_pamp_translocation", "circulating_il6_tnf_sasp", "vagal_neuroimmune_tone"),
        "states": ("mucosal_immune_containment", "neurovascular_bbb_reserve", "cytokine_mediator_flux", "vagal_resolution_gain", "neuroinflammatory_allostatic_load"),
        "defaults": (0.81, 0.84, 0.22, 0.60, 0.17),
        "description": "Couples gut/mucosal immune containment with systemic cytokine flux, blood-brain barrier permeability, and vagal resolution.",
    },
    {
        "axis_code": "cardiopulmonary",
        "module_code": "interorgan_cardiopulmonary",
        "title": "Cardio-Pulmonary Oxygen Delivery & Right-Ventricular Load Axis",
        "organs": ("ORG-LUNGS", "ORG-HEART"),
        "domain_ids": ("DOM-004", "DOM-002", "DOM-003"),
        "mediators": ("arterial_o2_delivery", "pulmonary_vascular_resistance", "hypoxic_vasoconstriction_signal"),
        "states": ("alveolar_gas_exchange_reserve", "biventricular_cardiac_reserve", "o2_pvr_mediator_flux", "chemoreflex_coupling_gain", "pulmonary_vascular_strain"),
        "defaults": (0.84, 0.82, 0.25, 0.62, 0.18),
        "description": "Couples alveolar-capillary oxygenation with pulmonary vascular resistance and biventricular ejection reserve.",
    },
)


def _build_interorgan_spec(cfg: dict[str, Any]) -> FourLayerModuleSpec:
    s_a, s_b, s_med, s_fb, s_cost = cfg["states"]
    a0, b0, m0, f0, c0 = cfg["defaults"]

    def rhs_fn(state: dict[str, float], params: dict[str, float], inputs: dict[str, float]) -> dict[str, float]:
        va = _clamp01(state[s_a])
        vb = _clamp01(state[s_b])
        vm = _clamp01(state[s_med])
        vf = _clamp01(state[s_fb])
        vc = _clamp01(state[s_cost])

        pert_a = inputs["organ_a_perturbation_stress"]
        pert_b = inputs["organ_b_perturbation_stress"]
        med_drive = inputs["mediator_amplification"]
        targeted_boost = inputs["targeted_organ_a_intervention"]
        coup = params["k_coupling"]

        # Mediator rises when either organ falters or mediator amplification is elevated; counter-balanced by feedback
        d_m = _bounded_rate(
            vm,
            coup * med_drive * (0.45 * (1.0 - va) + 0.45 * (1.0 - vb) + 0.20 * vc),
            params["k_clearance"] * (0.50 + 0.50 * vf),
        )
        # Adaptive feedback strengthens within homeostatic capacity unless chronically overloaded
        d_f = _bounded_rate(
            vf,
            params["k_feedback"] * (0.55 * va + 0.45 * vb) * (1.0 - 0.5 * vc),
            0.35 * (0.4 * vm + 0.6 * vc),
        )
        # Targeted Organ A intervention boosts A directly, while spillover / unbalanced mediator can burden Organ B or systemic strain
        d_a = _bounded_rate(
            va,
            params["k_organ_repair"] * (0.55 + 0.45 * targeted_boost) * (1.0 - 0.3 * vc),
            params["k_stress"] * (0.60 * pert_a + 0.40 * vm),
        )
        spillover_cost = max(0.0, targeted_boost - 0.35) * params["k_tradeoff_spillover"]
        d_b = _bounded_rate(
            vb,
            params["k_organ_repair"] * 0.50 * va * vf,
            params["k_stress"] * (0.55 * pert_b + 0.45 * vm) + spillover_cost,
        )
        d_c = _bounded_rate(
            vc,
            params["k_allostatic_cost"] * (0.45 * vm + 0.30 * pert_a + 0.25 * pert_b) + 0.80 * spillover_cost,
            params["k_clearance"] * 0.42 * min(va, vb),
        )
        return {s_a: d_a, s_b: d_b, s_med: d_m, s_fb: d_f, s_cost: d_c}

    def conservation_fn(
        trajectory: list[dict[str, float]],
        params: dict[str, float],
        inputs: dict[str, float],
    ) -> dict[str, Any]:
        start = trajectory[0]
        end = trajectory[-1]
        da = end[s_a] - start[s_a]
        db = end[s_b] - start[s_b]
        dcost = end[s_cost] - start[s_cost]
        tradeoff = (
            (da * db < 0.0)
            or (max(da, db) > 0.01 and dcost > 0.08)
            or (dcost > 0.20 and abs(da - db) > 0.25)
        )
        return {
            "axis_code": cfg["axis_code"],
            "coupled_organs": list(cfg["organs"]),
            "organ_a_reserve_delta": round(da, 6),
            "organ_b_reserve_delta": round(db, 6),
            "systemic_allostatic_cost_delta": round(dcost, 6),
            "interorgan_tradeoff_detected": tradeoff,
            "organism_benefit_assessment": (
                "single_organ_improvement_with_coupled_organ_or_systemic_tradeoff"
                if tradeoff
                else "exploratory_multi_organ_balance_uncalibrated"
            ),
        }

    def layer3_evaluator(
        qc: dict[str, Any],
        trajectory: list[dict[str, float]],
        context: BiologicalContext,
        evidence_records: list[EvidenceRecord],
        claims: list[str],
    ) -> dict[str, Any]:
        blockers: list[str] = []
        warnings: list[str] = []
        claims_text = " ".join(claims).lower()

        if qc.get("claims_causal_transitivity_from_topology", False) or any(
            kw in claims_text for kw in ("transitive", "graph reachability proves", "causal chain from network")
        ):
            blockers.append("causal_transitivity_from_topology_blocked")

        if not qc.get("study_context_match_verified", True):
            blockers.append("interorgan_sender_receiver_context_mismatch")

        has_pert = bool(qc.get("perturbation_or_rescue_present", True)) or any(
            e.supports_perturbation_inference for e in evidence_records
        )
        if not has_pert:
            warnings.append("no_perturbation_or_rescue_evidence_correlational_axis_only")
            if any(kw in claims_text for kw in ("cause", "causes", "causal", "drives", "rescues")):
                blockers.append("causal_interorgan_inference_requires_perturbation_or_rescue")

        if qc.get("claims_organism_benefit_from_single_organ_only", False) or not qc.get(
            "systemic_functional_end_points_measured", True
        ):
            blockers.append("organism_benefit_cannot_be_inferred_from_single_organ_only")

        start = trajectory[0]
        end = trajectory[-1]
        if (end[s_a] > start[s_a] and end[s_b] < start[s_b]) or (end[s_cost] - start[s_cost] > 0.08):
            warnings.append("simulated_interorgan_tradeoff_or_allostatic_cost_increase")

        return {
            "blockers": blockers,
            "warnings": warnings,
            "mechanism_specific_assessment": {
                "axis_code": cfg["axis_code"],
                "coupled_organs": list(cfg["organs"]),
                "candidate_mediators": list(cfg["mediators"]),
                "causal_transitivity_from_topology_blocked": True,
                "organism_benefit_requires_multi_organ_endpoints": True,
            },
        }

    nodes = tuple({"node_id": org, "role": "coupled_organ"} for org in cfg["organs"]) + tuple(
        {"node_id": med, "role": "circulating_or_neural_mediator"} for med in cfg["mediators"]
    )
    edges = (
        {"source": cfg["organs"][0], "target": cfg["mediators"][0], "relation": "candidate_mediator_release"},
        {"source": cfg["mediators"][0], "target": cfg["organs"][1], "relation": "candidate_target_modulation"},
        {"source": cfg["organs"][1], "target": cfg["organs"][0], "relation": "candidate_feedback_loop"},
    )

    return FourLayerModuleSpec(
        module_code=cfg["module_code"],
        endpoint=f"/biology/physiology/interorgan/{cfg['axis_code']}/run",
        module_version="5.0.0-M5",
        model_version_id=f"MOD-AXIS-{cfg['axis_code'].upper()}-M5",
        model_name=f"{cfg['title']} Coupled ODE Model",
        mechanism_codes=("AGE-10", "AGE-11"),
        default_domain_ids=cfg["domain_ids"],
        title=f"{cfg['title']} (Etapa 12)",
        description=cfg["description"],
        literature_basis="Hall & Hall whole-body homeostasis; MEDUSA 4.92.0-R non-transitive inter-organ graph rules.",
        compartments=cfg["organs"] + cfg["mediators"],
        structural_nodes=nodes,
        structural_edges=edges,
        state_names=cfg["states"],
        state_units={name: "normalized_fraction" for name in cfg["states"]},
        state_bounds={name: (0.0, 1.0) for name in cfg["states"]},
        default_initial={s_a: a0, s_b: b0, s_med: m0, s_fb: f0, s_cost: c0},
        default_parameters={
            "k_coupling": 0.45,
            "k_clearance": 0.42,
            "k_feedback": 0.48,
            "k_organ_repair": 0.45,
            "k_stress": 0.42,
            "k_tradeoff_spillover": 0.36,
            "k_allostatic_cost": 0.38,
        },
        parameter_bounds={
            "k_coupling": (0.01, 3.0),
            "k_clearance": (0.01, 3.0),
            "k_feedback": (0.01, 3.0),
            "k_organ_repair": (0.01, 3.0),
            "k_stress": (0.01, 3.0),
            "k_tradeoff_spillover": (0.0, 3.0),
            "k_allostatic_cost": (0.01, 3.0),
        },
        default_inputs={
            "organ_a_perturbation_stress": 0.25,
            "organ_b_perturbation_stress": 0.25,
            "mediator_amplification": 0.55,
            "targeted_organ_a_intervention": 0.20,
        },
        input_bounds={
            "organ_a_perturbation_stress": (0.0, 1.0),
            "organ_b_perturbation_stress": (0.0, 1.0),
            "mediator_amplification": (0.0, 1.0),
            "targeted_organ_a_intervention": (0.0, 1.0),
        },
        rhs_fn=rhs_fn,
        conservation_fn=conservation_fn,
        mechanistic_template={
            "time_unit": "time",
            "states": [
                {"name": "Organ_A", "unit": "a.u.", "description": f"Primary organ reserve ({cfg['organs'][0]})"},
                {"name": "Mediator_X", "unit": "a.u.", "description": f"Circulating/neural mediator ({cfg['mediators'][0]})"},
                {"name": "Organ_B", "unit": "a.u.", "description": f"Coupled target organ reserve ({cfg['organs'][-1]})"},
            ],
            "parameters": [
                {"name": "k_release", "unit": "1/time", "default_value": 0.38, "lower_bound": 0.01, "upper_bound": 3.0},
                {"name": "k_couple", "unit": "1/time", "default_value": 0.34, "lower_bound": 0.01, "upper_bound": 3.0},
                {"name": "k_resolve", "unit": "1/time", "default_value": 0.42, "lower_bound": 0.01, "upper_bound": 3.0},
            ],
            "reactions": [
                {
                    "reaction_id": f"{cfg['axis_code']}_mediator_secretion",
                    "rate_parameter": "k_release",
                    "reactants": {"Organ_A": 1},
                    "stoichiometry": {"Organ_A": -1, "Mediator_X": 1},
                },
                {
                    "reaction_id": f"{cfg['axis_code']}_target_transmission",
                    "rate_parameter": "k_couple",
                    "reactants": {"Mediator_X": 1},
                    "stoichiometry": {"Mediator_X": -1, "Organ_B": 1},
                },
                {
                    "reaction_id": f"{cfg['axis_code']}_feedback_recovery",
                    "rate_parameter": "k_resolve",
                    "reactants": {"Organ_B": 1},
                    "stoichiometry": {"Organ_B": -1, "Organ_A": 1},
                },
            ],
            "reference_notes": f"Mass-action SBML L3V2 / CellML 2.0 backbone for inter-organ axis {cfg['axis_code']}.",
        },
        layer3_evaluator=layer3_evaluator,
        required_calibration_data=(
            f"Paired longitudinal mediator assay ({', '.join(cfg['mediators'])}) across {', '.join(cfg['organs'])}",
            "Sender/receiver perturbation-rescue experiment across matched biological contexts",
            "Multi-organ functional and systemic adverse-outcome endpoints",
        ),
        calibration_block_reason=f"Inter-organ axis {cfg['axis_code']} remains uncalibrated pending multi-organ perturbation/rescue and longitudinal mediator data.",
        source_files=("atlas.py", "contracts.py", "core.py", "modules.py"),
    )


INTERORGAN_MODULES: tuple[FourLayerModuleSpec, ...] = tuple(_build_interorgan_spec(cfg) for cfg in _AXIS_DEFS)
AXIS_MODULE_BY_CODE: dict[str, FourLayerModuleSpec] = {
    cfg["axis_code"]: spec for cfg, spec in zip(_AXIS_DEFS, INTERORGAN_MODULES)
}

PHYSIOLOGY_MODULES: tuple[FourLayerModuleSpec, ...] = (
    TISSUE_MICROENV_SPEC,
    *ORGAN_MODULES,
    *INTERORGAN_MODULES,
)
PHYSIOLOGY_MODULE_BY_CODE: dict[str, FourLayerModuleSpec] = {
    spec.module_code: spec for spec in PHYSIOLOGY_MODULES
}
PHYSIOLOGY_SCALE_BY_CODE: dict[str, str] = {
    TISSUE_MICROENV_SPEC.module_code: "tissue",
    **{spec.module_code: "organ" for spec in ORGAN_MODULES},
    **{spec.module_code: "interorgan" for spec in INTERORGAN_MODULES},
}
