"""Read-only governed reader for GSE134986 RI6-RI15 empirical reports and mode comparisons."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EXPECTED_RI5_BUNDLE_SHA256 = "1c17d8b952f4afdf01ed11b441998a0968a12d897ea8870cb31dd5ca064747cc"


@dataclass(frozen=True)
class RiReportSpec:
    stage: str
    title: str
    filename: str
    focus: str


RI_REPORT_SPECS: tuple[RiReportSpec, ...] = (
    RiReportSpec("RI6", "Empirical multi-contrast transcriptomics ingestion & probe audits", "empirical_ri6_audit_summary.json", "ORA universe 16,115 genes; OMA1/DELE1/HRI perturbation probe checks"),
    RiReportSpec("RI7", "GEO vs DESeq2 concordance, PCA & structural identifiability envelopes", "empirical_ri7_concordance_and_identifiability.json", "28-sample matrix concordance & Coupled identifiability envelopes"),
    RiReportSpec("RI8", "Pathway core discovery, DOX confounder overlap & practical identifiability", "empirical_ri8_pathway_core_and_practical_identifiability.json", "OMA1/DELE1/HRI core partition vs DOX50 confounder & assay ranking"),
    RiReportSpec("RI9", "Confounder specificity panels & in-silico dose/noise bounds", "empirical_ri9_specificity_and_design.json", "Derived GMT specificity panels & non-identifiable dose/noise floor boundaries"),
    RiReportSpec("RI10", "Basal knockdown remodeling, epistasis decomposition & minimal budget", "empirical_ri10_basal_epistasis_and_budget.json", "Basal knockdown contrasts & quantitative cross-arm attenuation epistasis"),
    RiReportSpec("RI11", "Heteroscedastic replicate dispersion & cross-arm effect scaling", "empirical_ri11_heteroscedasticity_and_model_selection.json", "Control vs KD dispersion ratios & joint nuisance model selection frontier"),
    RiReportSpec("RI12", "Replicate leverage, affine scaling & washout recovery frontier", "empirical_ri12_heteroscedasticity_and_washout.json", "Sample leverage influence vs selection-free affine attenuation scaling"),
    RiReportSpec("RI13", "Correlated shared-control York EIV & heteroscedastic GLS washout", "empirical_ri13_correlated_eiv_and_gls_washout.json", "Shared-control covariance EIV adjustment & LOSO matrix check"),
    RiReportSpec("RI14", "Residual bifurcation, LOSO sensitivity & robust GLS washout design", "empirical_ri14_bifurcation_and_robust_gls.json", "Full 28-sample vs LOSO outlier bifurcation & robust GLS reallocation"),
    RiReportSpec("RI15", "Sample-covariance VIF bifurcation & Monte Carlo design verification", "empirical_ri15_vif_and_mc_verification.json", "Correlated panel VIF collinearity inflation & MC design verification"),
)

_SENSITIVE_PATH_KEYS = {
    "isolated_sqlite_db",
    "isolated_storage_dir",
    "derived_gmt_path",
    "bundle_zip",
}


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _sanitize_paths(value: Any) -> Any:
    """Replace absolute local filesystem paths with filename-only references for UI read-only inspection."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            if k in _SENSITIVE_PATH_KEYS and isinstance(v, str):
                cleaned[k] = Path(v).name
            else:
                cleaned[k] = _sanitize_paths(v)
        return cleaned
    if isinstance(value, list):
        return [_sanitize_paths(item) for item in value]
    return value


def _summarize_ri_payload(stage: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Extract compact quantitative highlights without fabricating missing metrics."""
    highlights: dict[str, Any] = {
        "analysis_mode": payload.get("analysis_mode"),
        "integration_release": payload.get("integration_release"),
        "schema": payload.get("schema"),
    }
    if stage == "RI6":
        highlights["audit_count"] = payload.get("audit_count")
        highlights["contrast_count"] = payload.get("contrast_count")
        highlights["sample_count"] = payload.get("sample_count")
        highlights["enrichment_universe_gene_count"] = payload.get("enrichment_universe_gene_count")
        highlights["published_supplements_status"] = payload.get("published_supplements_status")
    elif stage == "RI7":
        geo = payload.get("geo_vs_deseq2_concordance") or {}
        qc = payload.get("sample_qc_and_pca") or {}
        highlights["samples_compared_count"] = geo.get("samples_compared_count")
        highlights["geo_matrix_gene_count"] = geo.get("geo_matrix_gene_count")
        highlights["sample_qc_status"] = qc.get("status")
        highlights["samples_excluded_automatically"] = qc.get("samples_excluded_automatically")
    elif stage == "RI8":
        core = payload.get("pathway_core_discovery") or {}
        highlights["interaction_universe_gene_count"] = core.get("interaction_universe_gene_count")
        highlights["shared_core_gene_count"] = len(core.get("shared_core_all_gene_ids") or [])
    elif stage in ("RI9", "RI10"):
        gmt = payload.get("derived_gmt_summary") or {}
        highlights["derived_gmt_sha256"] = gmt.get("gmt_sha256")
        if "added_basal_knockdown_contrasts" in payload:
            highlights["added_basal_contrast_count"] = len(payload["added_basal_knockdown_contrasts"])
    elif stage in ("RI11", "RI12", "RI13", "RI14", "RI15"):
        highlights["attenuation_engine_version"] = payload.get("attenuation_engine_version")
        gmt = payload.get("derived_gmt_summary") or {}
        if "panel_count" in gmt:
            highlights["derived_panel_count"] = gmt.get("panel_count")
        if "bundle_source_sha256_unmodified" in payload:
            highlights["bundle_source_sha256_matches_frozen"] = (
                payload["bundle_source_sha256_unmodified"] == EXPECTED_RI5_BUNDLE_SHA256
            )
    return highlights


def collect_gse134986_ri_reports(*, gse_dir: Path | None = None, include_payloads: bool = False) -> dict[str, Any]:
    """Collect read-only summaries and verified SHA-256 digests of GSE134986 RI6-RI15 artifacts."""
    root = (gse_dir or (REPO_ROOT / "data" / "GSE134986")).resolve()
    reports_dir = root / "reports"
    bundle_path = root / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip"
    bundle_sha256 = _sha256_bytes(bundle_path.read_bytes()) if bundle_path.is_file() else None

    ri_reports: list[dict[str, Any]] = []
    for spec in RI_REPORT_SPECS:
        path = reports_dir / spec.filename
        if not path.is_file():
            entry: dict[str, Any] = {
                "stage": spec.stage,
                "title": spec.title,
                "filename": spec.filename,
                "focus": spec.focus,
                "available": False,
                "file_sha256": None,
                "calibration_gate": {"status": "blocked", "eligible_for_parameter_calibration": False},
                "highlights": {},
            }
            if include_payloads:
                entry["payload"] = None
            ri_reports.append(entry)
            continue
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8"))
        gate = data.get("calibration_gate") or {
            "status": "blocked",
            "eligible_for_parameter_calibration": False,
            "reason": "Empirical HEK293T RNA-seq reports remain exploratory; parameter calibration is blocked.",
        }
        entry = {
            "stage": spec.stage,
            "title": spec.title,
            "filename": spec.filename,
            "focus": spec.focus,
            "available": True,
            "file_sha256": _sha256_bytes(raw),
            "size_bytes": len(raw),
            "integration_release": data.get("integration_release"),
            "schema": data.get("schema"),
            "calibration_gate": gate,
            "highlights": _summarize_ri_payload(spec.stage, data),
        }
        if include_payloads:
            entry["payload"] = _sanitize_paths(data)
        ri_reports.append(entry)

    mode_cmp_path = reports_dir / "mode_comparison_historical-strict_vs_modern-reanalysis.json"
    mode_cmp: dict[str, Any] | None = None
    if mode_cmp_path.is_file():
        mc_raw = mode_cmp_path.read_bytes()
        mc_data = json.loads(mc_raw.decode("utf-8"))
        mode_cmp = {
            "filename": mode_cmp_path.name,
            "file_sha256": _sha256_bytes(mc_raw),
            "baseline_mode": mc_data.get("baseline_mode"),
            "comparison_mode": mc_data.get("comparison_mode"),
            "baseline_software_versions": mc_data.get("baseline_software_versions"),
            "comparison_software_versions": mc_data.get("comparison_software_versions"),
            "fdr_threshold": mc_data.get("fdr_threshold"),
            "all_contrasts_compared": mc_data.get("all_contrasts_compared"),
            "contrasts_compared_count": mc_data.get("contrasts_compared_count"),
            "min_spearman_rho": mc_data.get("min_spearman_rho"),
            "min_significant_jaccard": mc_data.get("min_significant_jaccard"),
            "max_abs_log2fc_delta_across_contrasts": mc_data.get("max_abs_log2fc_delta_across_contrasts"),
            "contrasts": mc_data.get("contrasts"),
        }

    dossier_path = reports_dir / "research_dossier.json"
    dossier: dict[str, Any] | None = None
    if dossier_path.is_file():
        d_raw = dossier_path.read_bytes()
        d_data = json.loads(d_raw.decode("utf-8"))
        dossier = {
            "filename": dossier_path.name,
            "file_sha256": _sha256_bytes(d_raw),
            "study": d_data.get("study"),
            "bioproject": d_data.get("bioproject"),
            "sra_study": d_data.get("sra_study"),
            "status": d_data.get("status"),
            "workflow_release": d_data.get("workflow_release"),
            "gates": d_data.get("gates"),
            "analysis_boundary": d_data.get("analysis_boundary"),
            "unmet_requirements": d_data.get("unmet_requirements"),
        }

    return {
        "schema": "medusa.gse134986.ri-reports-summary.v1",
        "study": "GSE134986",
        "bundle": {
            "filename": bundle_path.name,
            "present": bundle_path.is_file(),
            "sha256": bundle_sha256,
            "expected_frozen_sha256": EXPECTED_RI5_BUNDLE_SHA256,
            "frozen_integrity_verified": bundle_sha256 == EXPECTED_RI5_BUNDLE_SHA256,
        },
        "available_report_count": sum(1 for item in ri_reports if item["available"]),
        "total_report_count": len(ri_reports),
        "ri_reports": ri_reports,
        "mode_comparison": mode_cmp,
        "research_dossier": dossier,
        "epistemic_boundaries": {
            "clinical_use_authorized": False,
            "parameter_calibration_authorized": False,
            "calibration_gate": {
                "status": "blocked",
                "eligible_for_parameter_calibration": False,
                "reason": "GSE134986 is HEK293T bulk mRNA only; orthogonal protein/functional data and clinical certification remain blocked.",
            },
            "model_system_boundary": "HEK293T immortalized cell line bulk RNA-seq; non-interchangeable with primary human organs, physiological compartments, or aging endpoints.",
        },
    }


def get_gse134986_ri_report_detail(stage: str, *, gse_dir: Path | None = None) -> dict[str, Any] | None:
    """Return one sanitized GSE134986 empirical report payload (RI6..RI15 or DOSSIER/MODE_COMPARISON)."""
    normalized = stage.strip().upper()
    root = (gse_dir or (REPO_ROOT / "data" / "GSE134986")).resolve()
    reports_dir = root / "reports"
    extra_map = {
        "MODE_COMPARISON": "mode_comparison_historical-strict_vs_modern-reanalysis.json",
        "DOSSIER": "research_dossier.json",
    }
    filename = extra_map.get(normalized) or next(
        (spec.filename for spec in RI_REPORT_SPECS if spec.stage == normalized), None
    )
    if filename is None:
        return None
    target = reports_dir / filename
    if not target.is_file():
        return None
    raw = target.read_bytes()
    return {
        "stage": normalized,
        "filename": filename,
        "file_sha256": _sha256_bytes(raw),
        "size_bytes": len(raw),
        "clinical_use_authorized": False,
        "parameter_calibration_authorized": False,
        "payload": _sanitize_paths(json.loads(raw.decode("utf-8"))),
    }
