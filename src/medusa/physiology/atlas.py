"""Marco 5 / Etapa 11: Canonical 8-Organ Atlas, DOM-001..DOM-016 Mapping, and DomainState(t) Contract."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

from medusa.domain.catalog import DOMAIN_BY_ID, DOMAINS

REPO_ROOT = Path(__file__).resolve().parents[3]
ORGAN_ASSETS_DIR = REPO_ROOT / "assets" / "organs"

DOMAIN_STATE_AXES: tuple[str, ...] = ("F", "S", "M", "C", "ECM", "H", "R", "Q")

DOMAIN_STATE_DEFINITIONS: dict[str, str] = {
    "F": "Functional capacity: direct organ/tissue physiological output (never inferred from mRNA alone).",
    "S": "Structural integrity: macroscopic/histological architecture and barrier integrity.",
    "M": "Metabolic state: bioenergetics, substrate utilization, and oxidative/redox coupling.",
    "C": "Cellular composition: parenchymal, stromal, stem/progenitor, senescent, and immune fractions.",
    "ECM": "Microenvironment & extracellular matrix: stiffness, crosslinking, fibrosis, and microvascular perfusion.",
    "H": "Homeostatic regulation: feedback control, autonomic/endocrine gain, and compensatory load (Guyton).",
    "R": "Resilience / physiological reserve: perturbation recovery slope; requires longitudinal or washout protocol.",
    "Q": "Data quality, assay validity, missingness reason codes, and explicit uncertainty.",
}


@dataclass(frozen=True)
class OrganVisualAsset:
    """Immutable metadata and checksum for a curated 8-Organ Atlas visual file."""

    repo_relative_path: str
    desktop_source_filename: str
    media_type: str
    width_px: int
    height_px: int
    byte_size: int
    expected_sha256: str


@dataclass(frozen=True)
class OrganAtlasEntry:
    """Canonical representation of one organ in the MEDUSA 8-Organ Atlas."""

    organ_id: str
    organ_code: str
    module_code: str
    name: str
    primary_domain_ids: tuple[str, ...]
    companion_domain_ids: tuple[str, ...]
    hallmark_codes: tuple[str, ...]
    system_dimensions: tuple[str, ...]
    physiological_focus: str
    compensatory_masking_risk: str
    safety_risk_focus: tuple[str, ...]
    functional_units: tuple[str, ...]
    annotated_structures: tuple[str, ...]
    domain_state_descriptors: dict[str, str]
    visual_asset: OrganVisualAsset


ORGAN_ATLAS: tuple[OrganAtlasEntry, ...] = (
    OrganAtlasEntry(
        organ_id="ORG-BRAIN",
        organ_code="brain",
        module_code="organ_brain",
        name="Brain & Central Nervous System",
        primary_domain_ids=("DOM-001",),
        companion_domain_ids=("DOM-015",),
        hallmark_codes=("AGE-04", "AGE-05", "AGE-07", "AGE-08", "AGE-10", "AGE-11", "EXT-AGE-01"),
        system_dimensions=("SYS-01", "SYS-02", "SYS-03"),
        physiological_focus="Cerebral perfusion autoregulation, blood-brain barrier integrity, and synaptic metabolic reserve.",
        compensatory_masking_risk="Autoregulatory vasodilation and circuit recruitment can mask early neurovascular/synaptic reserve decline.",
        safety_risk_focus=("barrier_breakdown", "neuroinflammation", "excitotoxicity", "vascular_microbleed"),
        functional_units=("neurovascular unit / BBB", "synaptic networks", "glial-microglial niche", "ventricular CSF spaces"),
        annotated_structures=(
            "Frontal Lobe", "Parietal Lobe", "Temporal Lobe", "Occipital Lobe", "Limbic Lobe",
            "Corpus Callosum", "Thalamus", "Hypothalamus", "Pituitary", "Cerebellum",
            "Brain Stem", "Lateral Ventricle", "Third Ventricle", "Fourth Ventricle",
        ),
        domain_state_descriptors={
            "F": "Cognitive/sensorimotor functional reserve proxy",
            "S": "Parenchymal volume and blood-brain barrier integrity",
            "M": "Cerebral oxidative glucose/lactate bioenergetics",
            "C": "Neuronal, oligodendrocyte, astrocyte, and microglial activation balance",
            "ECM": "Perineuronal net & basal lamina remodeling",
            "H": "Cerebral autoregulation and neuroendocrine hypothalamic drive",
            "R": "Post-perturbation cognitive/perfusion recovery (longitudinal only)",
            "Q": "Explicit assay modality, motion/batch QC, and missingness codes",
        },
        visual_asset=OrganVisualAsset(
            repo_relative_path="assets/organs/brain.jpeg",
            desktop_source_filename="cerebro.jpeg",
            media_type="image/jpeg",
            width_px=1200,
            height_px=1040,
            byte_size=113418,
            expected_sha256="42a293e308b38d216df194f88d3514b27d7b4f71a467fa136cb28d2cb6c3b55d",
        ),
    ),
    OrganAtlasEntry(
        organ_id="ORG-HEART",
        organ_code="heart",
        module_code="organ_heart",
        name="Heart & Cardiovascular Pump",
        primary_domain_ids=("DOM-002", "DOM-003"),
        companion_domain_ids=(),
        hallmark_codes=("AGE-04", "AGE-06", "AGE-07", "AGE-08", "AGE-11", "EXT-AGE-01"),
        system_dimensions=("SYS-01", "SYS-02", "SYS-03"),
        physiological_focus="Systolic/diastolic ejection reserve, conduction stability, and coronary microvascular supply.",
        compensatory_masking_risk="Chronotropic/adrenergic sympathetic drive preserves resting cardiac output while driving ventricular hypertrophy and stiffness.",
        safety_risk_focus=("arrhythmogenesis", "myocardial_fibrosis", "hemodynamic_decompensation", "ischemic_mismatch"),
        functional_units=("ventricular myocardium", "cardiac conduction system", "valvular apparatus", "coronary microvasculature"),
        annotated_structures=(
            "Right atrium", "Left atrium", "Right ventricle", "Left ventricle",
            "Interventricular septum", "Tricuspid valve", "Pulmonary valve", "Mitral valve",
            "Aortic valve", "Chordae tendineae", "Papillary muscles", "Aorta",
            "Superior vena cava", "Inferior vena cava", "Pulmonary trunk",
            "Main pulmonary artery", "Right pulmonary artery", "Left pulmonary veins", "Right pulmonary veins",
        ),
        domain_state_descriptors={
            "F": "Contractile ejection and diastolic relaxation reserve",
            "S": "Chamber geometry, valve competence, and electrical conduction stability",
            "M": "Myocardial fatty-acid/glucose oxidative ATP capacity",
            "C": "Cardiomyocyte, cardiac fibroblast, and resident macrophage composition",
            "ECM": "Interstitial myocardial collagen crosslinking & arterial compliance",
            "H": "Baroreflex and adrenergic compensatory drive",
            "R": "Stress-echo/exercise recovery kinetics (longitudinal perturbation only)",
            "Q": "Hemodynamic load conditions and echo/ECG gating quality",
        },
        visual_asset=OrganVisualAsset(
            repo_relative_path="assets/organs/heart.jpeg",
            desktop_source_filename="coracao.jpeg",
            media_type="image/jpeg",
            width_px=1802,
            height_px=1752,
            byte_size=232085,
            expected_sha256="0d10b3e60592ebffeae653c72cf689bf9e6f6cbbc8a4958dedf139517acb9975",
        ),
    ),
    OrganAtlasEntry(
        organ_id="ORG-LIVER",
        organ_code="liver",
        module_code="organ_liver",
        name="Liver & Hepatobiliary System",
        primary_domain_ids=("DOM-005",),
        companion_domain_ids=("DOM-008",),
        hallmark_codes=("AGE-04", "AGE-05", "AGE-06", "AGE-07", "AGE-08", "AGE-11", "AGE-12", "EXT-AGE-01"),
        system_dimensions=("SYS-01", "SYS-02", "SYS-03"),
        physiological_focus="Metabolic clearance, synthetic function, dual portal/arterial perfusion, and sinusoidal fenestration.",
        compensatory_masking_risk="High hepatocyte functional redundancy can conceal progressive sinusoidal capillarization and stellate fibrosis until late stages.",
        safety_risk_focus=("fibrosis_progression", "portal_hypertension", "cholestatic_injury", "xenobiotic_toxicity"),
        functional_units=("hepatic lobule / zonation", "sinusoidal endothelium & Kupffer niche", "biliary canalicular tree"),
        annotated_structures=(
            "Hepatic parenchyma lobes", "Portal vein", "Hepatic artery",
            "Inferior vena cava", "Aorta", "Gall bladder", "Common bile duct",
        ),
        domain_state_descriptors={
            "F": "Metabolic clearance, gluconeogenesis, and plasma protein synthesis",
            "S": "Lobular zonation, canalicular polarity, and sinusoidal fenestration",
            "M": "Hepatic lipid oxidation, ketogenesis, and urea-cycle flux",
            "C": "Hepatocytes, stellate cells, LSECs, Kupffer cells, and biliary progenitors",
            "ECM": "Space-of-Disse collagen deposition and capillarization stiffness",
            "H": "Insulin/glucagon/FGF21 buffering and bile-acid FXR feedback",
            "R": "Partial-hepatectomy/metabolic tolerance recovery (longitudinal only)",
            "Q": "Fasting state, portal sampling provenance, and enzyme batch normalization",
        },
        visual_asset=OrganVisualAsset(
            repo_relative_path="assets/organs/liver.jpeg",
            desktop_source_filename="figado.jpeg",
            media_type="image/jpeg",
            width_px=2048,
            height_px=2007,
            byte_size=257917,
            expected_sha256="9305a8446243185104f01ec31afec46462031caffb49f3a3fd581d36c5e71720",
        ),
    ),
    OrganAtlasEntry(
        organ_id="ORG-MUSCLE",
        organ_code="muscle",
        module_code="organ_muscle",
        name="Skeletal Muscle & Musculoskeletal Interface",
        primary_domain_ids=("DOM-009",),
        companion_domain_ids=("DOM-010",),
        hallmark_codes=("AGE-05", "AGE-06", "AGE-07", "AGE-08", "AGE-09", "AGE-10", "EXT-AGE-01"),
        system_dimensions=("SYS-01", "SYS-02", "SYS-03"),
        physiological_focus="Force generation, glucose-sink metabolism, satellite-cell niche maintenance, and hierarchical ECM compliance.",
        compensatory_masking_risk="Motor-unit remodeling and glycolytic shift can maintain submaximal tasks while maximal torque and oxidative reserve fall.",
        safety_risk_focus=("fibrosis_myosteatosis", "denervation", "ectopic_ossification", "rhabdomyolysis_risk"),
        functional_units=("myofiber & neuromuscular junction", "satellite cell niche", "epimysium/perimysium/endomysium ECM", "capillary bed"),
        annotated_structures=(
            "Epimysium", "Perimysium", "Fascicle", "Endomysium", "Sarcolemma",
            "Myofibril", "Myofilaments", "Blood vessels", "Muscle bundle", "Tendon", "Bone",
        ),
        domain_state_descriptors={
            "F": "Specific force, power output, and insulin-stimulated glucose uptake",
            "S": "Myofiber cross-sectional integrity and neuromuscular junction continuity",
            "M": "Mitochondrial OXPHOS capacity and PCr recovery dynamics",
            "C": "Type I/II fibers, MuSCs/satellite cells, FAPs, and macrophages",
            "ECM": "Endomysial/perimysial collagen stiffness and microvascular capillary-to-fiber ratio",
            "H": "mTORC1/AMPK anabolic-autophagic balance and myokine signaling",
            "R": "Post-injury regeneration and fatigue recovery (longitudinal only)",
            "Q": "Biopsy fiber-type deconvolution and standardized dynamometry protocol",
        },
        visual_asset=OrganVisualAsset(
            repo_relative_path="assets/organs/skeletal_muscle.jpeg",
            desktop_source_filename="musculos.jpeg",
            media_type="image/jpeg",
            width_px=2048,
            height_px=1230,
            byte_size=214040,
            expected_sha256="be03108d06da68628206c9a7c5aa05fd0a76883da159fe683b4037ea4da6ddd2",
        ),
    ),
    OrganAtlasEntry(
        organ_id="ORG-LUNGS",
        organ_code="lungs",
        module_code="organ_lungs",
        name="Lungs & Alveolar-Capillary Gas Exchange System",
        primary_domain_ids=("DOM-004",),
        companion_domain_ids=(),
        hallmark_codes=("AGE-02", "AGE-05", "AGE-08", "AGE-09", "AGE-11", "EXT-AGE-01"),
        system_dimensions=("SYS-01", "SYS-02", "SYS-03"),
        physiological_focus="Alveolar gas diffusion, surfactant compliance, mucociliary clearance, and parenchymal elastin preservation.",
        compensatory_masking_risk="Elevated ventilatory drive and resting V/Q matching can hide substantial loss of alveolar diffusing reserve during exertion.",
        safety_risk_focus=("pulmonary_fibrosis", "alveolar_barrier_edema", "pulmonary_hypertension", "impaired_mucociliary_clearance"),
        functional_units=("conducting bronchioles", "alveolar type I/II epithelial niche", "alveolar-capillary membrane"),
        annotated_structures=(
            "Thyroid cartilage", "Cricoid cartilage", "Trachea", "Tracheal cartilages",
            "Right bronchus", "Left bronchus", "Bronchioles", "Alveoli",
            "Upper lobe", "Middle lobe", "Lower lobe", "Right lobe", "Left lobe", "Notch for the heart",
        ),
        domain_state_descriptors={
            "F": "Gas diffusion (DLCO proxy), ventilatory flow, and arterial oxygenation",
            "S": "Alveolar surface area, airway patency, and epithelial-endothelial barrier",
            "M": "AT2 surfactant phospholipid bioenergetics and hypoxic stress adaptation",
            "C": "AT1/AT2 cells, club/ciliated cells, fibroblasts, and alveolar macrophages",
            "ECM": "Elastin-to-collagen ratio and interstitial septal thickening",
            "H": "Chemoreceptor ventilatory drive and hypoxic pulmonary vasoconstriction",
            "R": "Post-challenge gas-exchange and compliance recovery (longitudinal only)",
            "Q": "Spirometry/DLCO hemoglobin correction and posture/exertion standardization",
        },
        visual_asset=OrganVisualAsset(
            repo_relative_path="assets/organs/lungs.jpeg",
            desktop_source_filename="pulmoes.jpeg",
            media_type="image/jpeg",
            width_px=2048,
            height_px=1287,
            byte_size=135232,
            expected_sha256="fc126a9fd6853eaf520487bd40e8eec41b39ce88324b650f14fde5898a77bb91",
        ),
    ),
    OrganAtlasEntry(
        organ_id="ORG-KIDNEYS",
        organ_code="kidneys",
        module_code="organ_kidneys",
        name="Kidneys & Renal-Electrolyte Filtration System",
        primary_domain_ids=("DOM-006",),
        companion_domain_ids=(),
        hallmark_codes=("AGE-01", "AGE-05", "AGE-07", "AGE-08", "AGE-11", "EXT-AGE-01"),
        system_dimensions=("SYS-01", "SYS-02", "SYS-03"),
        physiological_focus="Glomerular filtration, tubular solute/acid-base transport, and pressure-natriuresis homeostasis.",
        compensatory_masking_risk="Single-nephron hyperfiltration and RAAS activation preserve whole-kidney GFR proxy while accelerating glomerulosclerosis.",
        safety_risk_focus=("tubulointerstitial_fibrosis", "hyperfiltration_barotrauma", "electrolyte_dysregulation", "nephrotoxicity"),
        functional_units=("cortical glomerulus", "proximal/distal tubular segments", "medullary countercurrent interstitium"),
        annotated_structures=(
            "Renal cortex", "Renal medulla", "Renal pyramid", "Renal column", "Papilla",
            "Minor calyx", "Major calyx", "Renal pelvis", "Ureter", "Capsule",
            "Renal hilum", "Renal artery", "Renal vein", "Renal nerve",
        ),
        domain_state_descriptors={
            "F": "Glomerular filtration reserve and tubular reabsorption/concentration capacity",
            "S": "Functional nephron endowment and glomerular basement membrane integrity",
            "M": "Proximal tubule mitochondrial beta-oxidation and high ATP transport demand",
            "C": "Podocytes, tubular epithelium, mesangial cells, and infiltrating immune cells",
            "ECM": "Glomerulosclerosis and tubulointerstitial fibrotic matrix fraction",
            "H": "Tubuloglomerular feedback, RAAS gain, and pressure-natriuresis drive",
            "R": "Renal functional reserve under protein/hemodynamic challenge (longitudinal only)",
            "Q": "Serum/urine calibration, hydration context, and muscle-mass creatinine confounding",
        },
        visual_asset=OrganVisualAsset(
            repo_relative_path="assets/organs/kidneys.jpeg",
            desktop_source_filename="rins.jpeg",
            media_type="image/jpeg",
            width_px=1561,
            height_px=1392,
            byte_size=180703,
            expected_sha256="863a1d1fae6f5166aeababb0a333997caf6e6944e293436eaa0aacd92b2fdaae",
        ),
    ),
    OrganAtlasEntry(
        organ_id="ORG-ENDOCRINE",
        organ_code="endocrine",
        module_code="organ_endocrine",
        name="Endocrine Network & Pancreatic-Neuroendocrine Axes",
        primary_domain_ids=("DOM-007", "DOM-013"),
        companion_domain_ids=("DOM-014",),
        hallmark_codes=("AGE-04", "AGE-06", "AGE-07", "AGE-10", "AGE-11"),
        system_dimensions=("SYS-02", "SYS-03"),
        physiological_focus="Closed-loop pulsatile HPA/HPT/HPG/pancreatic signaling, hormone sensitivity, and circadian integration.",
        compensatory_masking_risk="Compensatory hypersecretion (e.g. hyperinsulinemia or elevated trophic hormones) masks declining beta-cell/glandular reserve and target sensitivity.",
        safety_risk_focus=("beta_cell_exhaustion", "axis_desensitization", "hypo_hyperglycemic_instability", "ectopic_endocrine_proliferation"),
        functional_units=("hypothalamic-pituitary trophic axis", "pancreatic islets", "thyroid-adrenal-gonadal glands"),
        annotated_structures=(
            "Hypothalamus and Pituitary gland", "Pineal gland", "Thyroid and Parathyroid glands",
            "Thymus", "Pancreas", "Adrenal gland", "Ovaries", "Testes",
        ),
        domain_state_descriptors={
            "F": "Dynamic secretory reserve and closed-loop glycemic/hormonal clearance",
            "S": "Islet/glandular endocrine cell mass and microvascular fenestration",
            "M": "Nutrient-sensing (IIS/mTOR/AMPK) and steroidogenic mitochondrial flux",
            "C": "Beta/alpha islet cells, pituitary/adrenal secretory lineages, and stromal niche",
            "ECM": "Islet amyloid/peri-islet matrix remodeling and glandular vascular density",
            "H": "Pulsatile negative-feedback loop gain and circadian neuroendocrine alignment",
            "R": "Dynamic clamp/tolerance challenge recovery (never single fasting static draw)",
            "Q": "Circadian timestamp, fasting status, and pulsatile sampling protocol",
        },
        visual_asset=OrganVisualAsset(
            repo_relative_path="assets/organs/endocrine_system.jpeg",
            desktop_source_filename="Sistema endócrino.jpeg",
            media_type="image/jpeg",
            width_px=2048,
            height_px=2047,
            byte_size=169920,
            expected_sha256="6118d5944913edf2eea6d08aa8dc05796dda9ac0e49e4916834b694f398b970e",
        ),
    ),
    OrganAtlasEntry(
        organ_id="ORG-IMMUNE",
        organ_code="immune",
        module_code="organ_immune",
        name="Immune, Lymphatic, Mucosal & Hematopoietic System",
        primary_domain_ids=("DOM-012", "DOM-016"),
        companion_domain_ids=("DOM-008", "DOM-011"),
        hallmark_codes=("AGE-01", "AGE-03", "AGE-08", "AGE-09", "AGE-10", "AGE-11", "AGE-12"),
        system_dimensions=("SYS-01", "SYS-02", "SYS-03"),
        physiological_focus="Adaptive repertoire diversity, thymic naive output, mucosal containment, and myeloid/inflammatory resolution.",
        compensatory_masking_risk="Elevated baseline innate cytokines/myeloid expansion can mimic active defense while masking narrowed adaptive repertoire and clonal hematopoiesis risk.",
        safety_risk_focus=("cytokine_storm", "autoimmunity_loss_of_tolerance", "clonal_hematopoiesis_bias", "barrier_translocation"),
        functional_units=("bone marrow HSC niche", "thymic cortex/medulla", "spleen & lymph nodes", "mucosal GALT/BALT & epithelial barriers"),
        annotated_structures=(
            "Bone Marrow", "Thymus", "Spleen", "Axillary lymph nodes", "Inguinal lymph nodes",
            "Peyer's patches", "Intestine", "Appendix", "Bronchus associated lymphoid tissue",
            "Adenoids", "Tonsils",
        ),
        domain_state_descriptors={
            "F": "Effective pathogen/senescent clearance without collateral immunopathology",
            "S": "Thymic architecture, lymphoid follicles, and mucosal gut/skin/airway barriers",
            "M": "Immunometabolic effector vs memory switch and NAD+/glycolytic balance",
            "C": "HSC myeloid/lymphoid bias, naive/memory T-B repertoire, and regulatory balance",
            "ECM": "Fibroblastic reticular network & barrier lamina propria stiffness",
            "H": "Pro- vs anti-inflammatory feedback resolution and tolerance checkpoints",
            "R": "Vaccine/antigen challenge and post-inflammation resolution (longitudinal only)",
            "Q": "Flow/scRNA composition deconvolution, acute infection exclusion, and batch QC",
        },
        visual_asset=OrganVisualAsset(
            repo_relative_path="assets/organs/immune_system.jpeg",
            desktop_source_filename="sistema imune.jpeg",
            media_type="image/jpeg",
            width_px=1440,
            height_px=1226,
            byte_size=109712,
            expected_sha256="0c1b1c9105502b2c50aac6678f89eb5ef47c140ab75af712a5c2fa84a38ff41d",
        ),
    ),
)

ORGAN_BY_ID: dict[str, OrganAtlasEntry] = {entry.organ_id: entry for entry in ORGAN_ATLAS}
ORGAN_BY_CODE: dict[str, OrganAtlasEntry] = {entry.organ_code: entry for entry in ORGAN_ATLAS}
ORGAN_BY_MODULE: dict[str, OrganAtlasEntry] = {entry.module_code: entry for entry in ORGAN_ATLAS}


def verify_organ_visual_integrity() -> dict[str, Any]:
    """Verify live SHA-256 and file size of every 8-Organ visual illustration on disk."""
    results: list[dict[str, Any]] = []
    all_verified = True
    for entry in ORGAN_ATLAS:
        asset = entry.visual_asset
        full_path = REPO_ROOT / asset.repo_relative_path
        if not full_path.is_file():
            all_verified = False
            results.append({
                "organ_id": entry.organ_id,
                "path": asset.repo_relative_path,
                "present": False,
                "sha256_match": False,
                "byte_size_match": False,
            })
            continue
        raw = full_path.read_bytes()
        digest = sha256(raw).hexdigest()
        sha_ok = digest == asset.expected_sha256
        size_ok = len(raw) == asset.byte_size
        all_verified = all_verified and sha_ok and size_ok
        results.append({
            "organ_id": entry.organ_id,
            "path": asset.repo_relative_path,
            "present": True,
            "sha256": digest,
            "sha256_match": sha_ok,
            "byte_size": len(raw),
            "byte_size_match": size_ok,
        })
    return {
        "total_visuals": len(ORGAN_ATLAS),
        "all_verified": all_verified,
        "visuals": results,
    }


def evaluate_domain_state_vector(
    *,
    organ_id: str,
    observed_slots: dict[str, Any],
    simulated_slots: dict[str, Any] | None = None,
    longitudinal_perturbation_present: bool = False,
    claims_organ_age_or_composite_score: bool = False,
) -> dict[str, Any]:
    """Evaluate DomainState(t) = {F, S, M, C, ECM, H, R, Q} enforcing MEDUSA epistemic boundaries."""
    entry = ORGAN_BY_ID.get(organ_id) or ORGAN_BY_CODE.get(organ_id)
    if entry is None:
        raise ValueError(f"Unknown organ_id: {organ_id}")

    simulated_slots = dict(simulated_slots or {})
    unknown_keys = sorted((set(observed_slots) | set(simulated_slots)) - set(DOMAIN_STATE_AXES))
    if unknown_keys:
        raise ValueError(f"Unknown DomainState(t) axes: {unknown_keys}")

    blockers: list[str] = []
    warnings: list[str] = []
    missing_observed: list[str] = []
    slots_report: dict[str, dict[str, Any]] = {}

    for axis in DOMAIN_STATE_AXES:
        obs_val = observed_slots.get(axis)
        sim_val = simulated_slots.get(axis)
        if obs_val is None and axis != "R" and axis != "Q":
            missing_observed.append(axis)
        if axis == "R" and obs_val is not None and not longitudinal_perturbation_present:
            blockers.append("resilience_R_requires_longitudinal_or_perturbation_protocol")
        slots_report[axis] = {
            "definition": DOMAIN_STATE_DEFINITIONS[axis],
            "organ_specific_meaning": entry.domain_state_descriptors[axis],
            "observed_value": obs_val if obs_val is not None else "not_measured",
            "simulated_proxy": sim_val if sim_val is not None else "not_simulated",
            "provenance_separation": "strict_observed_vs_simulated",
            "silent_zero_conversion_prohibited": True,
        }

    if "F" in missing_observed:
        warnings.append("functional_capacity_F_not_measured_molecular_cannot_substitute")
    if claims_organ_age_or_composite_score:
        blockers.append("organ_age_or_composite_health_score_prohibited_without_external_validation")
    if simulated_slots and not observed_slots:
        warnings.append("all_axes_are_simulated_or_missing_not_biological_measurements")

    return {
        "organ_id": entry.organ_id,
        "organ_code": entry.organ_code,
        "primary_domain_ids": list(entry.primary_domain_ids),
        "state_axes": list(DOMAIN_STATE_AXES),
        "slots": slots_report,
        "missing_observed_axes": missing_observed,
        "longitudinal_perturbation_present": longitudinal_perturbation_present,
        "status": "blocked" if blockers else "domain_state_recorded_research_only",
        "blockers": blockers,
        "warnings": warnings,
        "prohibited_outputs": {
            "organ_age_estimate": None,
            "biological_age": None,
            "composite_organ_health_score": None,
        },
        "clinical_use_authorized": False,
    }


def serialize_organ_entry(entry: OrganAtlasEntry) -> dict[str, Any]:
    """Convert an OrganAtlasEntry into a JSON-serializable API representation."""
    return {
        "organ_id": entry.organ_id,
        "organ_code": entry.organ_code,
        "module_code": entry.module_code,
        "name": entry.name,
        "primary_domains": [
            {"domain_id": did, "name": DOMAIN_BY_ID[did].name, "category": DOMAIN_BY_ID[did].category}
            for did in entry.primary_domain_ids
        ],
        "companion_domains": [
            {"domain_id": did, "name": DOMAIN_BY_ID[did].name, "category": DOMAIN_BY_ID[did].category}
            for did in entry.companion_domain_ids
        ],
        "hallmark_codes": list(entry.hallmark_codes),
        "system_dimensions": list(entry.system_dimensions),
        "physiological_focus": entry.physiological_focus,
        "compensatory_masking_risk": entry.compensatory_masking_risk,
        "safety_risk_focus": list(entry.safety_risk_focus),
        "functional_units": list(entry.functional_units),
        "annotated_structures": list(entry.annotated_structures),
        "domain_state_descriptors": dict(entry.domain_state_descriptors),
        "visual_asset": {
            "repo_relative_path": entry.visual_asset.repo_relative_path,
            "desktop_source_filename": entry.visual_asset.desktop_source_filename,
            "media_type": entry.visual_asset.media_type,
            "width_px": entry.visual_asset.width_px,
            "height_px": entry.visual_asset.height_px,
            "byte_size": entry.visual_asset.byte_size,
            "expected_sha256": entry.visual_asset.expected_sha256,
            "api_url": f"/biology/organs/atlas/{entry.organ_id}/visual",
        },
    }


def atlas_summary_payload() -> dict[str, Any]:
    """Return the complete 8-Organ Atlas with 16-domain coverage verification."""
    covered_domains = sorted(
        {
            did
            for entry in ORGAN_ATLAS
            for did in (*entry.primary_domain_ids, *entry.companion_domain_ids)
        }
    )
    catalog_domains = sorted(d.id for d in DOMAINS)
    return {
        "atlas_version": "5.0.0-M5",
        "total_organs": len(ORGAN_ATLAS),
        "domain_state_axes": list(DOMAIN_STATE_AXES),
        "domain_state_definitions": dict(DOMAIN_STATE_DEFINITIONS),
        "catalog_domain_coverage": {
            "total_registered_domains": len(catalog_domains),
            "covered_domain_ids": covered_domains,
            "uncovered_domain_ids": sorted(set(catalog_domains) - set(covered_domains)),
            "all_16_domains_mapped": covered_domains == catalog_domains,
        },
        "visual_integrity": verify_organ_visual_integrity(),
        "organs": [serialize_organ_entry(entry) for entry in ORGAN_ATLAS],
        "epistemic_limits": {
            "prohibits_organ_age_estimate": True,
            "prohibits_composite_organ_health_score": True,
            "clinical_use_authorized": False,
        },
    }

