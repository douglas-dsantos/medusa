"""Four-layer specifications for Marco 4 cellular modules: Autophagy, DNA Repair, Epigenetics, Stem Cells."""

from __future__ import annotations

from typing import Any

from medusa.biology.common import BiologicalContext, EvidenceRecord
from medusa.cellular.core import FourLayerModuleSpec


def _clip01(x: float) -> float:
    return min(1.0, max(0.0, x))


def _pos(x: float) -> float:
    return max(0.0, x)


def _hill(x: float, half_max: float = 0.25) -> float:
    xp = _pos(x)
    return xp / (half_max + xp) if (half_max + xp) > 0.0 else 0.0


# ---------------------------------------------------------------------------
# 1. Autophagy / Disabled Macroautophagy (AGE-05)
# ---------------------------------------------------------------------------

def _autophagy_rhs(
    state: dict[str, float],
    params: dict[str, float],
    inputs: dict[str, float],
) -> dict[str, float]:
    init_sig = _clip01(state["initiation_signal"])
    autoph = _clip01(state["autophagosome_pool"])
    autolys = _clip01(state["autolysosome_pool"])
    cargo = _clip01(state["cargo_burden"])
    lys_cap = _clip01(state["lysosomal_capacity"])

    ampk_drive = _clip01(inputs["ampk_activation"])
    mtorc1_brake = _clip01(inputs["mtorc1_activity"])
    lys_stress = _clip01(inputs["lysosomal_stress"])
    blockade = _clip01(inputs["fusion_blockade"])

    drive = params["k_init"] * ampk_drive * (1.0 - 0.85 * mtorc1_brake) * (1.0 - init_sig)
    d_init = drive - params["k_init_decay"] * init_sig

    formation_flux = params["k_form"] * init_sig * (0.25 + 0.75 * _hill(cargo, 0.2)) * (1.0 - autoph)
    fusion_flux = params["k_fuse"] * autoph * lys_cap * (1.0 - blockade) * (1.0 - autolys)
    d_autoph = formation_flux - fusion_flux - params["k_autoph_leak"] * autoph

    clearance_flux = params["k_clear"] * autolys * lys_cap
    d_autolys = fusion_flux - clearance_flux

    cargo_in = params["k_cargo_in"] * (0.3 + 0.7 * (1.0 - init_sig)) * (1.0 - cargo)
    cargo_cleared = params["k_cargo_sequestration"] * clearance_flux * cargo
    d_cargo = cargo_in - cargo_cleared

    d_lys = (
        params["k_lys_biogen"] * (1.0 - lys_cap) * (0.4 + 0.6 * ampk_drive)
        - params["k_lys_decay"] * (0.2 + lys_stress + 0.5 * cargo) * lys_cap
    )
    return {
        "initiation_signal": d_init,
        "autophagosome_pool": d_autoph,
        "autolysosome_pool": d_autolys,
        "cargo_burden": d_cargo,
        "lysosomal_capacity": d_lys,
    }


def _autophagy_conservation(
    trajectory: list[dict[str, float]],
    params: dict[str, float],
    inputs: dict[str, float],
) -> dict[str, Any]:
    first, last = trajectory[0], trajectory[-1]
    autoph_delta = last["autophagosome_pool"] - first["autophagosome_pool"]
    autolys_delta = last["autolysosome_pool"] - first["autolysosome_pool"]
    cargo_delta = last["cargo_burden"] - first["cargo_burden"]
    blockade = inputs["fusion_blockade"]
    productive_clearance_proxy = round(
        params["k_clear"] * last["autolysosome_pool"] * last["lysosomal_capacity"] * (1.0 - blockade),
        6,
    )
    if autoph_delta > 0.03 and blockade >= 0.4:
        kinetic_regime = "autophagosome_accumulation_from_fusion_or_lysosomal_blockade"
    elif autolys_delta > 0.0 and cargo_delta <= 0.0:
        kinetic_regime = "productive_autophagic_clearance_proxy"
    else:
        kinetic_regime = "steady_or_subthreshold_turnover_proxy"
    return {
        "open_system": True,
        "compartment_deltas": {
            "autophagosome_pool_delta": round(autoph_delta, 6),
            "autolysosome_pool_delta": round(autolys_delta, 6),
            "cargo_burden_delta": round(cargo_delta, 6),
        },
        "terminal_clearance_flux_proxy": productive_clearance_proxy,
        "kinetic_regime": kinetic_regime,
        "static_marker_disambiguation_note": (
            "Accumulated autophagosomes with impaired fusion/lysosomal pH yield elevated LC3-II without increased flux."
        ),
    }


def _autophagy_layer3(
    qc: dict[str, Any],
    trajectory: list[dict[str, float]],
    _context: BiologicalContext,
    _evidence: list[EvidenceRecord],
    claims: list[str],
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    blocked_claims: list[str] = []
    mode = qc["flux_assay_mode"]
    bafa = qc["bafilomycin_or_cq_delta"]
    lys_qc = qc["lysosomal_ph_or_cathepsin_qc"]

    if mode == "static_marker_only":
        warnings.append("static_lc3_or_p62_snapshots_do_not_measure_autophagic_flux")
        if qc["claims_autophagic_flux_change"] or any(
            token in " ".join(claims).lower() for token in ("flux", "clearance", "autophagy_increased")
        ):
            blockers.append("static_lc3_p62_cannot_infer_autophagic_flux")
            blocked_claims.append("inferred_autophagic_flux_change_from_static_markers")

    if mode == "lysosomal_inhibitor_clamp" and bafa != "observed_increase" and qc["claims_autophagic_flux_change"]:
        blockers.append("missing_or_negative_lysosomal_clamp_delta_for_flux_claim")
        blocked_claims.append("unverified_autophagic_flux_induction")

    if lys_qc == "impaired":
        warnings.append("lysosomal_acidification_or_cathepsin_qc_impaired")
        if qc["claims_autophagic_flux_change"]:
            blocked_claims.append("productive_clearance_blocked_by_lysosomal_impairment")

    return {
        "assessment": {
            "flux_assay_mode": mode,
            "bafilomycin_or_cq_delta": bafa,
            "lysosomal_qc_status": lys_qc,
            "flux_inference_permitted": mode != "static_marker_only" and lys_qc != "impaired",
            "simulated_terminal_cargo_burden": trajectory[-1]["cargo_burden"],
        },
        "blockers": blockers,
        "warnings": warnings,
        "blocked_claims": blocked_claims,
    }


AUTOPHAGY_SPEC = FourLayerModuleSpec(
    module_code="autophagy_flux",
    endpoint="POST /biology/cellular/autophagy/run",
    module_version="1.0.0",
    model_version_id="MEDUSA-CELL-AUTOPHAGY-1.0.0",
    model_name="MEDUSA Autophagy & Lysosomal Flux Four-Layer Module",
    mechanism_codes=("AGE-05",),
    default_domain_ids=("DOM-005", "DOM-009"),
    title="Disabled Macroautophagy & Autophagic Flux Discrimination (AGE-05)",
    description=(
        "Four-layer cellular module separating autophagosome formation (ULK1/LC3-II), "
        "lysosomal fusion/clearance capacity, and Bafilomycin/CQ flux-control assays."
    ),
    literature_basis="Lopez-Otin et al. 2023 (AGE-05); Klionsky et al. autophagy flux assay guidelines.",
    compartments=("cytosol", "phagophore", "autophagosome", "autolysosome", "lysosome"),
    structural_nodes=(
        {"id": "AMPK_ULK1", "label": "AMPK / ULK1 initiation", "role": "activator"},
        {"id": "MTORC1", "label": "mTORC1 nutrient brake", "role": "inhibitor"},
        {"id": "AUTOPHAGOSOME", "label": "LC3-II+ autophagosome", "role": "intermediate_pool"},
        {"id": "AUTOLYSOSOME", "label": "Fused autolysosome", "role": "clearance_pool"},
        {"id": "DAMAGED_CARGO", "label": "p62/SQSTM1 + damaged organelles", "role": "substrate"},
    ),
    structural_edges=(
        {"source": "AMPK_ULK1", "target": "AUTOPHAGOSOME", "relation": "initiates"},
        {"source": "MTORC1", "target": "AMPK_ULK1", "relation": "inhibits"},
        {"source": "DAMAGED_CARGO", "target": "AUTOPHAGOSOME", "relation": "sequestered_by"},
        {"source": "AUTOPHAGOSOME", "target": "AUTOLYSOSOME", "relation": "fuses_with_lysosome"},
    ),
    state_names=(
        "initiation_signal",
        "autophagosome_pool",
        "autolysosome_pool",
        "cargo_burden",
        "lysosomal_capacity",
    ),
    state_units={
        "initiation_signal": "a.u.",
        "autophagosome_pool": "a.u.",
        "autolysosome_pool": "a.u.",
        "cargo_burden": "a.u.",
        "lysosomal_capacity": "a.u.",
    },
    state_bounds={
        "initiation_signal": (0.0, 1.0),
        "autophagosome_pool": (0.0, 1.0),
        "autolysosome_pool": (0.0, 1.0),
        "cargo_burden": (0.0, 1.0),
        "lysosomal_capacity": (0.0, 1.0),
    },
    default_initial={
        "initiation_signal": 0.4,
        "autophagosome_pool": 0.2,
        "autolysosome_pool": 0.15,
        "cargo_burden": 0.3,
        "lysosomal_capacity": 0.8,
    },
    default_parameters={
        "k_init": 0.45,
        "k_init_decay": 0.25,
        "k_form": 0.65,
        "k_fuse": 0.70,
        "k_autoph_leak": 0.05,
        "k_clear": 0.55,
        "k_cargo_in": 0.20,
        "k_cargo_sequestration": 0.75,
        "k_lys_biogen": 0.30,
        "k_lys_decay": 0.15,
    },
    parameter_bounds={
        "k_init": (0.01, 2.5),
        "k_init_decay": (0.01, 2.0),
        "k_form": (0.01, 3.0),
        "k_fuse": (0.01, 3.0),
        "k_autoph_leak": (0.0, 1.0),
        "k_clear": (0.01, 3.0),
        "k_cargo_in": (0.0, 2.0),
        "k_cargo_sequestration": (0.01, 3.0),
        "k_lys_biogen": (0.0, 2.0),
        "k_lys_decay": (0.0, 2.0),
    },
    default_inputs={"ampk_activation": 0.6, "mtorc1_activity": 0.25, "lysosomal_stress": 0.1, "fusion_blockade": 0.0},
    input_bounds={
        "ampk_activation": (0.0, 1.0),
        "mtorc1_activity": (0.0, 1.0),
        "lysosomal_stress": (0.0, 1.0),
        "fusion_blockade": (0.0, 1.0),
    },
    rhs_fn=_autophagy_rhs,
    conservation_fn=_autophagy_conservation,
    mechanistic_template={
        "time_unit": "time",
        "states": [
            {"name": "A_phagophore", "unit": "a.u.", "description": "Autophagosome formation intermediate"},
            {"name": "A_lysosome", "unit": "a.u.", "description": "Fused autolysosome pool"},
            {"name": "C_recycled", "unit": "a.u.", "description": "Recycled degraded cargo sink"},
        ],
        "parameters": [
            {"name": "k_fuse", "unit": "1/time", "default_value": 0.7, "lower_bound": 0.01, "upper_bound": 3.0},
            {"name": "k_clear", "unit": "1/time", "default_value": 0.55, "lower_bound": 0.01, "upper_bound": 3.0},
        ],
        "reactions": [
            {
                "reaction_id": "autophagosome_fusion",
                "rate_parameter": "k_fuse",
                "reactants": {"A_phagophore": 1},
                "stoichiometry": {"A_phagophore": -1, "A_lysosome": 1},
            },
            {
                "reaction_id": "lysosomal_clearance",
                "rate_parameter": "k_clear",
                "reactants": {"A_lysosome": 1},
                "stoichiometry": {"A_lysosome": -1, "C_recycled": 1},
            },
        ],
        "reference_notes": "First-order mass-action skeletal backbone of macroautophagy flux for SBML/CellML interchange.",
    },
    layer3_evaluator=_autophagy_layer3,
    required_calibration_data=(
        "Paired lysosomal-clamp (Bafilomycin A1 / chloroquine) longitudinal autophagic flux LC3-II / p62 time-series",
        "Tissue-matched lysosomal V-ATPase / cathepsin B activity assays",
    ),
    calibration_block_reason="Autophagy kinetic parameters are uncalibrated synthetic proxies without paired flux-clamp proteomics.",
)


# ---------------------------------------------------------------------------
# 2. DNA Repair / Genomic Instability & DDR (AGE-01 + AGE-02)
# ---------------------------------------------------------------------------

def _dna_repair_rhs(
    state: dict[str, float],
    params: dict[str, float],
    inputs: dict[str, float],
) -> dict[str, float]:
    ssb = _clip01(state["ssb_oxidative_lesions"])
    dsb = _clip01(state["dsb_lesions"])
    rep = _clip01(state["repair_complex_active"])
    chk = _clip01(state["checkpoint_activation"])
    unres = _clip01(state["unresolved_damage_burden"])

    ros_stress = _clip01(inputs["genotoxic_ros_load"])
    rep_stress = _clip01(inputs["replication_stress"])
    telo_uncap = _clip01(inputs["telomere_uncapping_load"])

    ssb_in = params["k_ssb_in"] * (0.2 + ros_stress + 0.4 * rep_stress) * (1.0 - ssb)
    ssb_clear = params["k_ber_ner"] * rep * (ssb / (params["km_ssb"] + ssb))
    ssb_to_dsb = params["k_fork_collapse"] * rep_stress * ssb * (1.0 - dsb)
    d_ssb = ssb_in - ssb_clear - ssb_to_dsb

    dsb_in = params["k_dsb_in"] * (0.2 * ros_stress + 0.5 * rep_stress + 0.4 * telo_uncap) * (1.0 - dsb)
    dsb_clear = params["k_dsb_repair"] * rep * (0.4 + 0.6 * chk) * (dsb / (params["km_dsb"] + dsb))
    dsb_overflow = params["k_misrepair"] * max(0.0, dsb - params["sat_threshold"]) * (1.0 - unres)
    d_dsb = dsb_in + ssb_to_dsb - dsb_clear - dsb_overflow

    signal = _clip01(0.4 * ssb + dsb + 0.5 * telo_uncap)
    d_rep = params["k_rep_recruit"] * signal * (1.0 - rep) - params["k_rep_decay"] * rep * (1.0 - 0.5 * signal)
    d_chk = params["k_chk_act"] * _hill(dsb + 0.5 * telo_uncap, 0.18) * (1.0 - chk) - params["k_chk_decay"] * chk
    d_unres = dsb_overflow + params["k_telo_drift"] * telo_uncap * (1.0 - unres)

    return {
        "ssb_oxidative_lesions": d_ssb,
        "dsb_lesions": d_dsb,
        "repair_complex_active": d_rep,
        "checkpoint_activation": d_chk,
        "unresolved_damage_burden": d_unres,
    }


def _dna_repair_conservation(
    trajectory: list[dict[str, float]],
    params: dict[str, float],
    inputs: dict[str, float],
) -> dict[str, Any]:
    last = trajectory[-1]
    dsb_end = last["dsb_lesions"]
    saturation_ratio = round(dsb_end / (params["km_dsb"] + dsb_end), 6) if (params["km_dsb"] + dsb_end) > 0 else 0.0
    total_lesion_load = round(
        trajectory[-1]["ssb_oxidative_lesions"] + trajectory[-1]["dsb_lesions"] + trajectory[-1]["unresolved_damage_burden"],
        6,
    )
    return {
        "open_system": True,
        "dsb_michaelis_menten_saturation_fraction": saturation_ratio,
        "terminal_cumulative_lesion_index_proxy": total_lesion_load,
        "repair_saturated": dsb_end > params["sat_threshold"],
        "telomere_uncapping_input": inputs["telomere_uncapping_load"],
        "epistemic_note": (
            "Michaelis-Menten repair saturation demonstrates non-linear DSB overflow under synthetic bounds; "
            "it is not a somatic mutation clock."
        ),
    }


def _dna_repair_layer3(
    qc: dict[str, Any],
    trajectory: list[dict[str, float]],
    _context: BiologicalContext,
    _evidence: list[EvidenceRecord],
    claims: list[str],
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    blocked_claims: list[str] = []

    if qc["claims_biological_age_from_mutation_rate"] or any(
        "biological age" in c.lower() for c in claims
    ):
        blockers.append("mutation_rate_or_ddr_foci_cannot_establish_biological_age")
        blocked_claims.append("biological_age_estimate_from_mutation_or_damage_load")

    if qc["pathway_specificity_measured"] == "both_nhej_and_hr" and not qc["cell_cycle_phase_controlled"]:
        blockers.append("hr_pathway_interpretation_requires_cell_cycle_phase_control")
        blocked_claims.append("unnormalized_hr_vs_nhej_pathway_balance")

    if not qc["telomere_dysfunction_confounder_checked"]:
        warnings.append("gamma_h2ax_foci_without_telomere_tif_check_may_conflate_age01_and_age02")

    if qc["damage_assay_type"] == "gamma_h2ax_foci":
        warnings.append("gamma_h2ax_foci_reflects_ddr_signaling_not_direct_physical_dsb_count_alone")

    return {
        "assessment": {
            "damage_assay_type": qc["damage_assay_type"],
            "pathway_specificity_measured": qc["pathway_specificity_measured"],
            "cell_cycle_phase_controlled": qc["cell_cycle_phase_controlled"],
            "terminal_unresolved_damage_burden": trajectory[-1]["unresolved_damage_burden"],
            "mutation_clock_age_claims_blocked": True,
        },
        "blockers": blockers,
        "warnings": warnings,
        "blocked_claims": blocked_claims,
    }


DNA_REPAIR_SPEC = FourLayerModuleSpec(
    module_code="dna_repair_ddr",
    endpoint="POST /biology/cellular/dna-repair/run",
    module_version="1.0.0",
    model_version_id="MEDUSA-CELL-DNA-REPAIR-1.0.0",
    model_name="MEDUSA Genomic Instability & DNA Damage Response Four-Layer Module",
    mechanism_codes=("AGE-01", "AGE-02"),
    default_domain_ids=("DOM-012", "DOM-016"),
    title="Genomic Instability, Saturable DNA Repair & Checkpoint Triage (AGE-01 / AGE-02)",
    description=(
        "Four-layer cellular module contrasting BER/NER vs NHEJ/HR saturable repair capacity, "
        "telomere-uncapping DDR crosstalk, and cell-cycle phase confounder controls."
    ),
    literature_basis="Lopez-Otin et al. 2023 (AGE-01, AGE-02); Alberts et al. genome maintenance & checkpoint triage.",
    compartments=("nucleus", "replication_fork", "telomere_end", "ddr_foci"),
    structural_nodes=(
        {"id": "SSB_OX_DAMAGE", "label": "SSB / 8-oxoG lesion pool", "role": "primary_lesion"},
        {"id": "DSB_LESION", "label": "Double-strand break pool", "role": "severe_lesion"},
        {"id": "TELOMERE_TIF", "label": "Uncapped telomere DDR signal", "role": "age02_crosstalk"},
        {"id": "BER_NER_NHEJ_HR", "label": "Saturable DNA repair complexes", "role": "repair_machinery"},
        {"id": "P53_CHK_GATE", "label": "ATM/ATR-p53-CHK checkpoint", "role": "triage_gate"},
    ),
    structural_edges=(
        {"source": "SSB_OX_DAMAGE", "target": "DSB_LESION", "relation": "fork_collapse_escalation"},
        {"source": "TELOMERE_TIF", "target": "P53_CHK_GATE", "relation": "activates_persistent_ddr"},
        {"source": "DSB_LESION", "target": "BER_NER_NHEJ_HR", "relation": "recruits_repair"},
        {"source": "DSB_LESION", "target": "P53_CHK_GATE", "relation": "triggers_checkpoint"},
    ),
    state_names=(
        "ssb_oxidative_lesions",
        "dsb_lesions",
        "repair_complex_active",
        "checkpoint_activation",
        "unresolved_damage_burden",
    ),
    state_units={k: "a.u." for k in (
        "ssb_oxidative_lesions",
        "dsb_lesions",
        "repair_complex_active",
        "checkpoint_activation",
        "unresolved_damage_burden",
    )},
    state_bounds={k: (0.0, 1.0) for k in (
        "ssb_oxidative_lesions",
        "dsb_lesions",
        "repair_complex_active",
        "checkpoint_activation",
        "unresolved_damage_burden",
    )},
    default_initial={
        "ssb_oxidative_lesions": 0.15,
        "dsb_lesions": 0.08,
        "repair_complex_active": 0.35,
        "checkpoint_activation": 0.15,
        "unresolved_damage_burden": 0.05,
    },
    default_parameters={
        "k_ssb_in": 0.35,
        "k_ber_ner": 0.70,
        "km_ssb": 0.20,
        "k_fork_collapse": 0.18,
        "k_dsb_in": 0.22,
        "k_dsb_repair": 0.60,
        "km_dsb": 0.15,
        "k_misrepair": 0.25,
        "sat_threshold": 0.25,
        "k_rep_recruit": 0.75,
        "k_rep_decay": 0.30,
        "k_chk_act": 0.80,
        "k_chk_decay": 0.35,
        "k_telo_drift": 0.08,
    },
    parameter_bounds={
        "k_ssb_in": (0.0, 2.0),
        "k_ber_ner": (0.01, 3.0),
        "km_ssb": (0.02, 1.0),
        "k_fork_collapse": (0.0, 1.5),
        "k_dsb_in": (0.0, 2.0),
        "k_dsb_repair": (0.01, 3.0),
        "km_dsb": (0.02, 1.0),
        "k_misrepair": (0.0, 2.0),
        "sat_threshold": (0.05, 0.9),
        "k_rep_recruit": (0.01, 3.0),
        "k_rep_decay": (0.01, 2.0),
        "k_chk_act": (0.01, 3.0),
        "k_chk_decay": (0.01, 2.0),
        "k_telo_drift": (0.0, 1.0),
    },
    default_inputs={"genotoxic_ros_load": 0.35, "replication_stress": 0.2, "telomere_uncapping_load": 0.1},
    input_bounds={
        "genotoxic_ros_load": (0.0, 1.0),
        "replication_stress": (0.0, 1.0),
        "telomere_uncapping_load": (0.0, 1.0),
    },
    rhs_fn=_dna_repair_rhs,
    conservation_fn=_dna_repair_conservation,
    mechanistic_template={
        "time_unit": "time",
        "states": [
            {"name": "L_ssb", "unit": "a.u.", "description": "Single-strand oxidative DNA lesion proxy"},
            {"name": "L_dsb", "unit": "a.u.", "description": "Double-strand break lesion proxy"},
            {"name": "R_repaired", "unit": "a.u.", "description": "Restored genome locus state"},
            {"name": "U_instability", "unit": "a.u.", "description": "Unresolved rearrangement state"},
        ],
        "parameters": [
            {"name": "k_collapse", "unit": "1/time", "default_value": 0.18, "lower_bound": 0.01, "upper_bound": 2.0},
            {"name": "k_repair", "unit": "1/time", "default_value": 0.60, "lower_bound": 0.01, "upper_bound": 3.0},
            {"name": "k_misrepair", "unit": "1/time", "default_value": 0.25, "lower_bound": 0.01, "upper_bound": 2.0},
        ],
        "reactions": [
            {
                "reaction_id": "ssb_fork_collapse_to_dsb",
                "rate_parameter": "k_collapse",
                "reactants": {"L_ssb": 1},
                "stoichiometry": {"L_ssb": -1, "L_dsb": 1},
            },
            {
                "reaction_id": "dsb_faithful_repair",
                "rate_parameter": "k_repair",
                "reactants": {"L_dsb": 1},
                "stoichiometry": {"L_dsb": -1, "R_repaired": 1},
            },
            {
                "reaction_id": "dsb_unresolved_overflow",
                "rate_parameter": "k_misrepair",
                "reactants": {"L_dsb": 1},
                "stoichiometry": {"L_dsb": -1, "U_instability": 1},
            },
        ],
        "reference_notes": "First-order mass-action skeletal backbone of DDR lesion triage for SBML/CellML interchange.",
    },
    layer3_evaluator=_dna_repair_layer3,
    required_calibration_data=(
        "Paired comet/BLESS/DSB kinetic repair curves stratified by G1 vs S/G2 cell-cycle phase",
        "Telomere-dysfunction-induced foci (TIF) vs non-telomeric DSB longitudinal separation dataset",
    ),
    calibration_block_reason="DDR saturation thresholds are synthetic proxies without time-resolved DSB repair calibration.",
)


# ---------------------------------------------------------------------------
# 3. Epigenetic Regulation & Chromatin Drift (AGE-03)
# ---------------------------------------------------------------------------

def _epigenetic_rhs(
    state: dict[str, float],
    params: dict[str, float],
    inputs: dict[str, float],
) -> dict[str, float]:
    eu = _clip01(state["euchromatin_regulated"])
    het = _clip01(state["heterochromatin_silenced"])
    drift = _clip01(state["epigenetic_drift_proxy"])
    cof = _clip01(state["maintenance_cofactor_reserve"])

    rep_turn = _clip01(inputs["replication_turnover"])
    infl_stress = _clip01(inputs["inflammatory_chromatin_stress"])
    cof_supply = _clip01(inputs["cofactor_supply"])

    het_loss = params["k_het_erosion"] * (0.25 + rep_turn + infl_stress) * het
    het_maint = params["k_het_maint"] * cof * (1.0 - het) * max(0.0, 1.0 - drift)
    d_het = het_maint - het_loss

    eu_gain = params["k_eu_shift"] * het_loss * (1.0 - eu)
    eu_restore = params["k_eu_silencing"] * cof * eu
    d_eu = eu_gain - eu_restore

    d_drift = (
        params["k_drift_rate"] * (rep_turn + 0.6 * infl_stress) * (1.0 - 0.7 * cof) * (1.0 - drift)
        - params["k_drift_remodel"] * cof * (1.0 - infl_stress) * drift
    )
    d_cof = params["k_cof_in"] * cof_supply * (1.0 - cof) - params["k_cof_use"] * (0.3 + infl_stress + 0.4 * rep_turn) * cof
    return {
        "euchromatin_regulated": d_eu,
        "heterochromatin_silenced": d_het,
        "epigenetic_drift_proxy": d_drift,
        "maintenance_cofactor_reserve": d_cof,
    }


def _epigenetic_conservation(
    trajectory: list[dict[str, float]],
    _params: dict[str, float],
    _inputs: dict[str, float],
) -> dict[str, Any]:
    first, last = trajectory[0], trajectory[-1]
    chromatin_ratio_initial = round(first["heterochromatin_silenced"] / max(first["euchromatin_regulated"], 1e-4), 6)
    chromatin_ratio_final = round(last["heterochromatin_silenced"] / max(last["euchromatin_regulated"], 1e-4), 6)
    return {
        "open_system": True,
        "heterochromatin_to_euchromatin_ratio_initial": chromatin_ratio_initial,
        "heterochromatin_to_euchromatin_ratio_final": chromatin_ratio_final,
        "drift_delta": round(last["epigenetic_drift_proxy"] - first["epigenetic_drift_proxy"], 6),
        "epigenetic_clock_prohibition": (
            "Simulated chromatin drift trajectories cannot serve as biological age clocks or rejuvenation endpoints."
        ),
    }


def _epigenetic_layer3(
    qc: dict[str, Any],
    trajectory: list[dict[str, float]],
    _context: BiologicalContext,
    _evidence: list[EvidenceRecord],
    claims: list[str],
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    blocked_claims: list[str] = []

    if qc["claims_epigenetic_clock_biological_age"] or any(
        token in " ".join(claims).lower() for token in ("biological age", "clock", "rejuvenat")
    ):
        blockers.append("epigenetic_clock_biological_age_claims_blocked")
        blocked_claims.append("biological_age_or_rejuvenation_from_epigenetic_clock")

    if not qc["cell_type_composition_deconvolved"]:
        blockers.append("uncorrected_cell_type_composition_confounding")
        blocked_claims.append("cell_intrinsic_epigenetic_remodeling_without_deconvolution")

    if not qc["batch_control_verified"]:
        blockers.append("epigenomic_batch_effect_control_not_verified")

    if qc["assay_platform"] in {"wgbs", "rrbs", "epic_850k"} and not qc["bisulfite_conversion_qc_passed"]:
        blockers.append("bisulfite_conversion_qc_failed")

    if qc["assay_platform"] == "clock_composite_only":
        warnings.append("composite_clock_scores_lack_locus_or_cell_state_mechanistic_resolution")

    return {
        "assessment": {
            "assay_platform": qc["assay_platform"],
            "cell_type_composition_deconvolved": qc["cell_type_composition_deconvolved"],
            "batch_control_verified": qc["batch_control_verified"],
            "epigenetic_clock_age_claims_blocked": True,
            "terminal_epigenetic_drift_proxy": trajectory[-1]["epigenetic_drift_proxy"],
        },
        "blockers": blockers,
        "warnings": warnings,
        "blocked_claims": blocked_claims,
    }


EPIGENETIC_SPEC = FourLayerModuleSpec(
    module_code="epigenetic_remodeling",
    endpoint="POST /biology/cellular/epigenetic/run",
    module_version="1.0.0",
    model_version_id="MEDUSA-CELL-EPIGENETIC-1.0.0",
    model_name="MEDUSA Epigenetic Regulation & Chromatin Drift Four-Layer Module",
    mechanism_codes=("AGE-03",),
    default_domain_ids=("DOM-005", "DOM-012"),
    title="Epigenetic Regulation, Chromatin Drift & Composition-Confounder Gate (AGE-03)",
    description=(
        "Four-layer cellular module capturing writer/eraser maintenance and cofactor coupling, "
        "heterochromatin erosion, cell-composition deconvolution, and strict epigenetic-clock claim blocking."
    ),
    literature_basis="Lopez-Otin et al. 2023 (AGE-03); chromatin maintenance vs tissue-composition confounding.",
    compartments=("euchromatin", "heterochromatin", "nuclear_cofactor_pool"),
    structural_nodes=(
        {"id": "COFACTOR_POOL", "label": "SAM / alpha-KG / NAD+ cofactor reserve", "role": "metabolic_coupler"},
        {"id": "HETEROCHROMATIN", "label": "H3K9me3 / H3K27me3 / DNAm domain", "role": "silenced_state"},
        {"id": "EUCHROMATIN", "label": "Accessible active chromatin", "role": "open_state"},
        {"id": "EPIGENETIC_DRIFT", "label": "Stochastic maintenance loss / drift", "role": "drift_state"},
    ),
    structural_edges=(
        {"source": "COFACTOR_POOL", "target": "HETEROCHROMATIN", "relation": "supports_maintenance"},
        {"source": "HETEROCHROMATIN", "target": "EUCHROMATIN", "relation": "erosion_shift"},
        {"source": "HETEROCHROMATIN", "target": "EPIGENETIC_DRIFT", "relation": "maintenance_drift"},
    ),
    state_names=(
        "euchromatin_regulated",
        "heterochromatin_silenced",
        "epigenetic_drift_proxy",
        "maintenance_cofactor_reserve",
    ),
    state_units={k: "a.u." for k in (
        "euchromatin_regulated",
        "heterochromatin_silenced",
        "epigenetic_drift_proxy",
        "maintenance_cofactor_reserve",
    )},
    state_bounds={k: (0.0, 1.0) for k in (
        "euchromatin_regulated",
        "heterochromatin_silenced",
        "epigenetic_drift_proxy",
        "maintenance_cofactor_reserve",
    )},
    default_initial={
        "euchromatin_regulated": 0.35,
        "heterochromatin_silenced": 0.65,
        "epigenetic_drift_proxy": 0.10,
        "maintenance_cofactor_reserve": 0.80,
    },
    default_parameters={
        "k_het_erosion": 0.25,
        "k_het_maint": 0.45,
        "k_eu_shift": 0.35,
        "k_eu_silencing": 0.30,
        "k_drift_rate": 0.30,
        "k_drift_remodel": 0.15,
        "k_cof_in": 0.50,
        "k_cof_use": 0.35,
    },
    parameter_bounds={
        "k_het_erosion": (0.01, 2.0),
        "k_het_maint": (0.01, 2.5),
        "k_eu_shift": (0.01, 2.0),
        "k_eu_silencing": (0.01, 2.0),
        "k_drift_rate": (0.0, 2.0),
        "k_drift_remodel": (0.0, 2.0),
        "k_cof_in": (0.01, 3.0),
        "k_cof_use": (0.01, 2.0),
    },
    default_inputs={"replication_turnover": 0.3, "inflammatory_chromatin_stress": 0.15, "cofactor_supply": 0.7},
    input_bounds={
        "replication_turnover": (0.0, 1.0),
        "inflammatory_chromatin_stress": (0.0, 1.0),
        "cofactor_supply": (0.0, 1.0),
    },
    rhs_fn=_epigenetic_rhs,
    conservation_fn=_epigenetic_conservation,
    mechanistic_template={
        "time_unit": "time",
        "states": [
            {"name": "C_het", "unit": "a.u.", "description": "Silenced heterochromatin domain"},
            {"name": "C_eu", "unit": "a.u.", "description": "Accessible euchromatin domain"},
            {"name": "C_drift", "unit": "a.u.", "description": "Chromatin maintenance drift sink"},
        ],
        "parameters": [
            {"name": "k_erosion", "unit": "1/time", "default_value": 0.25, "lower_bound": 0.01, "upper_bound": 2.0},
            {"name": "k_repress", "unit": "1/time", "default_value": 0.30, "lower_bound": 0.01, "upper_bound": 2.0},
            {"name": "k_drift", "unit": "1/time", "default_value": 0.20, "lower_bound": 0.01, "upper_bound": 2.0},
        ],
        "reactions": [
            {
                "reaction_id": "heterochromatin_opening",
                "rate_parameter": "k_erosion",
                "reactants": {"C_het": 1},
                "stoichiometry": {"C_het": -1, "C_eu": 1},
            },
            {
                "reaction_id": "euchromatin_re_silencing",
                "rate_parameter": "k_repress",
                "reactants": {"C_eu": 1},
                "stoichiometry": {"C_eu": -1, "C_het": 1},
            },
            {
                "reaction_id": "chromatin_maintenance_drift",
                "rate_parameter": "k_drift",
                "reactants": {"C_het": 1},
                "stoichiometry": {"C_het": -1, "C_drift": 1},
            },
        ],
        "reference_notes": "First-order mass-action skeletal backbone of chromatin state drift for SBML/CellML interchange.",
    },
    layer3_evaluator=_epigenetic_layer3,
    required_calibration_data=(
        "Cell-type-sorted or scATAC/single-cell methylome time-series paired with SAM/NAD+ metabolomics",
        "Multi-batch technical replicate bisulfite/ChIP reference controls",
    ),
    calibration_block_reason="Chromatin drift parameters are uncalibrated synthetic proxies and biological-age clocks are prohibited.",
)


# ---------------------------------------------------------------------------
# 4. Stem Cell Exhaustion & Quiescence / Self-Renewal Dynamics (AGE-09)
# ---------------------------------------------------------------------------

def _stem_cell_rhs(
    state: dict[str, float],
    params: dict[str, float],
    inputs: dict[str, float],
) -> dict[str, float]:
    q_pool = _clip01(state["quiescent_pool"])
    s_pool = _clip01(state["active_stem_pool"])
    p_pool = _clip01(state["progenitor_pool"])
    e_pool = _clip01(state["exhausted_pool"])
    niche = _clip01(state["niche_integrity"])

    injury = _clip01(inputs["regenerative_demand"])
    inflamm = _clip01(inputs["niche_inflammation"])
    asym = _clip01(inputs["asymmetric_division_fraction"])

    act_flux = params["k_activate"] * (0.15 + injury + 0.35 * inflamm) * q_pool
    reentry_flux = params["k_quiesce"] * niche * (1.0 - 0.6 * inflamm) * s_pool
    diff_flux = params["k_diff"] * (1.0 - asym) * s_pool
    exhaust_flux = params["k_exhaust"] * (0.2 + inflamm + (1.0 - niche)) * s_pool
    prog_turnover = params["k_prog_clear"] * p_pool

    d_q = reentry_flux - act_flux
    d_s = act_flux - reentry_flux - diff_flux - exhaust_flux
    d_p = diff_flux - prog_turnover
    d_e = exhaust_flux
    d_niche = params["k_niche_repair"] * (1.0 - niche) * (1.0 - inflamm) - params["k_niche_loss"] * inflamm * niche

    return {
        "quiescent_pool": d_q,
        "active_stem_pool": d_s,
        "progenitor_pool": d_p,
        "exhausted_pool": d_e,
        "niche_integrity": d_niche,
    }


def _stem_cell_conservation(
    trajectory: list[dict[str, float]],
    _params: dict[str, float],
    inputs: dict[str, float],
) -> dict[str, Any]:
    first, last = trajectory[0], trajectory[-1]
    initial_stem_reserve = first["quiescent_pool"] + first["active_stem_pool"]
    final_stem_reserve = last["quiescent_pool"] + last["active_stem_pool"]
    exhausted_gain = last["exhausted_pool"] - first["exhausted_pool"]
    initial_total_compartments = (
        first["quiescent_pool"] + first["active_stem_pool"] + first["progenitor_pool"] + first["exhausted_pool"]
    )
    final_total_compartments = (
        last["quiescent_pool"] + last["active_stem_pool"] + last["progenitor_pool"] + last["exhausted_pool"]
    )
    return {
        "open_system": True,
        "initial_stem_reserve_proxy": round(initial_stem_reserve, 6),
        "final_stem_reserve_proxy": round(final_stem_reserve, 6),
        "quiescent_pool_delta": round(last["quiescent_pool"] - first["quiescent_pool"], 6),
        "exhausted_pool_gain": round(exhausted_gain, 6),
        "compartment_pool_sum_initial": round(initial_total_compartments, 6),
        "compartment_pool_sum_final": round(final_total_compartments, 6),
        "asymmetric_division_fraction": inputs["asymmetric_division_fraction"],
        "exhaustion_warning": (
            "Quiescent stem depletion occurred despite transient progenitor expansion."
            if (last["quiescent_pool"] < first["quiescent_pool"] and exhausted_gain > 0.05)
            else "No rapid quiescence exhaustion signature in simulated window."
        ),
    }


def _stem_cell_layer3(
    qc: dict[str, Any],
    trajectory: list[dict[str, float]],
    _context: BiologicalContext,
    _evidence: list[EvidenceRecord],
    claims: list[str],
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    blocked_claims: list[str] = []
    potency_assay = qc["functional_potency_assay"]

    if qc["claims_clinical_regeneration_or_rejuvenation"] or any(
        token in " ".join(claims).lower() for token in ("rejuvenat", "clinical regenerat", "therapy")
    ):
        blockers.append("clinical_regeneration_or_rejuvenation_claims_blocked")
        blocked_claims.append("unverified_clinical_regeneration_or_rejuvenation")

    if potency_assay in {"surface_marker_flow_only", "sc_transcriptomic_signature_only"}:
        blockers.append("surface_marker_or_transcriptome_cannot_establish_functional_potency")
        blocked_claims.append("inferred_regenerative_potency_from_markers_or_scrna")

    if not qc["genomic_stability_checked"]:
        blockers.append("genomic_stability_and_safety_monitoring_required_per_atala_standard")
        blocked_claims.append("safety_unverified_stem_cell_expansion")

    if not qc["niche_inflammation_controlled"]:
        warnings.append("uncontrolled_niche_inflammation_confounds_intrinsic_stem_potency")

    if not qc["asymmetric_division_verified"]:
        warnings.append("asymmetric_vs_symmetric_division_split_inferred_without_lineage_tracing")

    return {
        "assessment": {
            "functional_potency_assay": potency_assay,
            "genomic_stability_checked": qc["genomic_stability_checked"],
            "niche_inflammation_controlled": qc["niche_inflammation_controlled"],
            "final_quiescent_pool": trajectory[-1]["quiescent_pool"],
            "final_exhausted_pool": trajectory[-1]["exhausted_pool"],
            "clinical_regeneration_authorized": False,
        },
        "blockers": blockers,
        "warnings": warnings,
        "blocked_claims": blocked_claims,
    }


STEM_CELL_SPEC = FourLayerModuleSpec(
    module_code="stem_cell_dynamics",
    endpoint="POST /biology/cellular/stem-cell/run",
    module_version="1.0.0",
    model_version_id="MEDUSA-CELL-STEM-CELL-1.0.0",
    model_name="MEDUSA Stem Cell Exhaustion & Quiescence Dynamics Four-Layer Module",
    mechanism_codes=("AGE-09",),
    default_domain_ids=("DOM-009", "DOM-016"),
    title="Stem Cell Exhaustion, Quiescence Loss & Niche Safety Gate (AGE-09)",
    description=(
        "Four-layer cellular module separating quiescent-to-active stem transition, "
        "asymmetric vs differentiation exhaustion compartments, functional potency evidence, "
        "and Atala-aligned genomic-stability monitoring."
    ),
    literature_basis="Lopez-Otin et al. 2023 (AGE-09); Atala et al. regenerative medicine heterogeneity & genomic stability.",
    compartments=("stem_cell_niche", "quiescent_g0", "active_cycling", "progenitor_committed", "exhausted_senescent"),
    structural_nodes=(
        {"id": "QUIESCENT_STEM", "label": "Quiescent G0 stem pool (Q)", "role": "reserve_pool"},
        {"id": "ACTIVE_STEM", "label": "Activated cycling stem pool (S)", "role": "self_renewal_hub"},
        {"id": "PROGENITOR", "label": "Committed progenitor pool (P)", "role": "differentiated_output"},
        {"id": "EXHAUSTED_POOL", "label": "Exhausted / senescent pool (E)", "role": "loss_sink"},
        {"id": "NICHE_MICROENV", "label": "Stem-cell niche integrity", "role": "microenvironment_regulator"},
    ),
    structural_edges=(
        {"source": "QUIESCENT_STEM", "target": "ACTIVE_STEM", "relation": "activation"},
        {"source": "ACTIVE_STEM", "target": "QUIESCENT_STEM", "relation": "quiescence_reentry"},
        {"source": "ACTIVE_STEM", "target": "PROGENITOR", "relation": "symmetric_commitment"},
        {"source": "ACTIVE_STEM", "target": "EXHAUSTED_POOL", "relation": "replicative_or_niche_exhaustion"},
    ),
    state_names=(
        "quiescent_pool",
        "active_stem_pool",
        "progenitor_pool",
        "exhausted_pool",
        "niche_integrity",
    ),
    state_units={k: "a.u." for k in (
        "quiescent_pool",
        "active_stem_pool",
        "progenitor_pool",
        "exhausted_pool",
        "niche_integrity",
    )},
    state_bounds={k: (0.0, 1.0) for k in (
        "quiescent_pool",
        "active_stem_pool",
        "progenitor_pool",
        "exhausted_pool",
        "niche_integrity",
    )},
    default_initial={
        "quiescent_pool": 0.55,
        "active_stem_pool": 0.25,
        "progenitor_pool": 0.15,
        "exhausted_pool": 0.05,
        "niche_integrity": 0.80,
    },
    default_parameters={
        "k_activate": 0.35,
        "k_quiesce": 0.30,
        "k_diff": 0.45,
        "k_exhaust": 0.18,
        "k_prog_clear": 0.25,
        "k_niche_repair": 0.20,
        "k_niche_loss": 0.25,
    },
    parameter_bounds={
        "k_activate": (0.01, 2.0),
        "k_quiesce": (0.01, 2.0),
        "k_diff": (0.01, 2.5),
        "k_exhaust": (0.0, 2.0),
        "k_prog_clear": (0.01, 2.0),
        "k_niche_repair": (0.0, 2.0),
        "k_niche_loss": (0.0, 2.0),
    },
    default_inputs={"regenerative_demand": 0.35, "niche_inflammation": 0.15, "asymmetric_division_fraction": 0.6},
    input_bounds={
        "regenerative_demand": (0.0, 1.0),
        "niche_inflammation": (0.0, 1.0),
        "asymmetric_division_fraction": (0.0, 1.0),
    },
    rhs_fn=_stem_cell_rhs,
    conservation_fn=_stem_cell_conservation,
    mechanistic_template={
        "time_unit": "time",
        "states": [
            {"name": "Q_stem", "unit": "a.u.", "description": "Quiescent stem-cell pool"},
            {"name": "S_active", "unit": "a.u.", "description": "Activated stem-cell pool"},
            {"name": "P_prog", "unit": "a.u.", "description": "Committed progenitor pool"},
            {"name": "E_exhausted", "unit": "a.u.", "description": "Exhausted pool"},
        ],
        "parameters": [
            {"name": "k_act", "unit": "1/time", "default_value": 0.35, "lower_bound": 0.01, "upper_bound": 2.0},
            {"name": "k_quiesce", "unit": "1/time", "default_value": 0.30, "lower_bound": 0.01, "upper_bound": 2.0},
            {"name": "k_diff", "unit": "1/time", "default_value": 0.45, "lower_bound": 0.01, "upper_bound": 2.5},
            {"name": "k_exhaust", "unit": "1/time", "default_value": 0.18, "lower_bound": 0.01, "upper_bound": 2.0},
        ],
        "reactions": [
            {
                "reaction_id": "quiescent_to_active",
                "rate_parameter": "k_act",
                "reactants": {"Q_stem": 1},
                "stoichiometry": {"Q_stem": -1, "S_active": 1},
            },
            {
                "reaction_id": "active_to_quiescent",
                "rate_parameter": "k_quiesce",
                "reactants": {"S_active": 1},
                "stoichiometry": {"S_active": -1, "Q_stem": 1},
            },
            {
                "reaction_id": "active_to_progenitor",
                "rate_parameter": "k_diff",
                "reactants": {"S_active": 1},
                "stoichiometry": {"S_active": -1, "P_prog": 1},
            },
            {
                "reaction_id": "active_to_exhausted",
                "rate_parameter": "k_exhaust",
                "reactants": {"S_active": 1},
                "stoichiometry": {"S_active": -1, "E_exhausted": 1},
            },
        ],
        "reference_notes": "First-order mass-action skeletal backbone of quiescent-to-exhausted stem transitions for SBML/CellML interchange.",
    },
    layer3_evaluator=_stem_cell_layer3,
    required_calibration_data=(
        "Longitudinal lineage-tracing / competitive serial transplantation functional potency assays",
        "Karyotype / CNV / TP53 clonal genomic-stability surveillance across passages",
    ),
    calibration_block_reason="Stem-cell pool rates are synthetic proxies lacking functional transplantation potency and safety data.",
)


CELLULAR_MODULES: tuple[FourLayerModuleSpec, ...] = (
    AUTOPHAGY_SPEC,
    DNA_REPAIR_SPEC,
    EPIGENETIC_SPEC,
    STEM_CELL_SPEC,
)
MODULE_BY_CODE: dict[str, FourLayerModuleSpec] = {spec.module_code: spec for spec in CELLULAR_MODULES}

