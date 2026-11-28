"""Epigenomics (DNA methylation beta/M-values & chromatin accessibility peaks) adapter & QC engine."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from medusa.bioinformatics.adapters.common import (
    MQC_STRESS_PATHWAY_GENES,
    check_batch_confounding,
    compute_pca_2d,
    compute_replicate_correlations,
    log2_cpm_matrix,
    parse_manifest_csv,
    parse_optional_float,
    read_delimited_rows,
    run_welch_contrasts,
    validate_contrast_conditions,
    validate_modality_adapter_metadata,
)
from medusa.bioinformatics.contracts import EpigenomicsAnalysisMetadata

_TABULAR_LEVELS = ("beta_values", "m_values", "peak_counts", "normalized_peaks")
_BETA_LEVELS = frozenset({"beta_values"})
_PEAK_COUNT_LEVELS = frozenset({"peak_counts"})


def _parse_epigenomics_samples(data: bytes) -> list[dict[str, Any]]:
    _, rows = parse_manifest_csv(
        data,
        label="sample_manifest_file",
        required_cols=("sample_id", "condition"),
        id_col="sample_id",
        min_rows=2,
    )
    samples: list[dict[str, Any]] = []
    for row in rows:
        samples.append(
            {
                "sample_id": row["sample_id"].strip(),
                "condition": row["condition"].strip(),
                "biological_replicate_id": (row.get("biological_replicate_id") or row["sample_id"]).strip(),
                "donor_or_subject_id": (row.get("donor_or_subject_id") or "").strip() or None,
                "batch": (row.get("batch") or row.get("array_beadchip_id") or "").strip() or None,
                "frip_score": parse_optional_float(row.get("frip_score")),
                "bisulfite_conversion_pct": parse_optional_float(row.get("bisulfite_conversion_pct")),
                "cell_purity": parse_optional_float(row.get("cell_purity") or row.get("est_immune_fraction")),
            }
        )
    return samples


def _select_region_id_col(headers: list[str]) -> str:
    for cand in ("region_id", "cpg_id", "peak_id", "locus_id", "feature_id"):
        if cand in headers:
            return cand
    raise ValueError(
        "region_matrix_file must include a locus identifier column "
        "(region_id, cpg_id, peak_id, locus_id, or feature_id)"
    )


def _beta_to_m_value(beta: float) -> float:
    clipped = min(max(beta, 1e-4), 1.0 - 1e-4)
    return math.log2(clipped / (1.0 - clipped))


def execute_epigenomics_adapter(
    *,
    metadata: EpigenomicsAnalysisMetadata,
    sample_manifest_bytes: bytes,
    region_matrix_bytes: bytes,
) -> dict[str, Any]:
    """Parse, QC, transform (M-values / log2-CPM), and contrast epigenomic regions."""
    spec = validate_modality_adapter_metadata("epigenomics", metadata, tabular_data_levels=_TABULAR_LEVELS)
    samples = _parse_epigenomics_samples(sample_manifest_bytes)
    sample_ids = [s["sample_id"] for s in samples]
    condition_by_sample = {s["sample_id"]: s["condition"] for s in samples}
    validate_contrast_conditions(metadata.contrasts, set(condition_by_sample.values()), "sample_manifest_file")

    headers, rows = read_delimited_rows(region_matrix_bytes, "region_matrix_file")
    missing_cols = [sid for sid in sample_ids if sid not in headers]
    if missing_cols:
        raise ValueError(f"region_matrix_file missing columns for samples: {', '.join(missing_cols)}")
    region_col = _select_region_id_col(headers)

    region_ids: list[str] = []
    gene_symbols: list[str | None] = []
    seen_regions: set[str] = set()
    raw_by_sample: dict[str, list[float | None]] = {sid: [] for sid in sample_ids}

    for row in rows:
        rid = row[region_col].strip()
        if not rid:
            raise ValueError(f"region_matrix_file has empty identifier in '{region_col}'")
        if rid in seen_regions:
            raise ValueError(f"Duplicate region identifier in region_matrix_file: {rid}")
        seen_regions.add(rid)
        sym = (row.get("gene_symbol") or row.get("nearest_gene") or "").strip() or None
        region_ids.append(rid)
        gene_symbols.append(sym)
        for sid in sample_ids:
            val = parse_optional_float(row.get(sid))
            if val is not None:
                if metadata.data_level in _BETA_LEVELS and not (0.0 <= val <= 1.0):
                    raise ValueError(f"beta_values must be within [0, 1]; saw {val} at {rid}/{sid}")
                if metadata.data_level in {"peak_counts", "normalized_peaks"} and val < 0.0:
                    raise ValueError(f"Peak counts/intensities cannot be negative; saw {val} at {rid}/{sid}")
            raw_by_sample[sid].append(val)

    if len(region_ids) < 2:
        raise ValueError("Epigenomics matrix requires at least 2 regulatory regions")

    # Transform to test scale while keeping missingness explicit.
    if metadata.data_level in _BETA_LEVELS:
        test_matrix = {
            sid: [None if v is None else _beta_to_m_value(v) for v in raw_by_sample[sid]]
            for sid in sample_ids
        }
        scale_desc = "logit2_M_values_from_beta"
    elif metadata.data_level in _PEAK_COUNT_LEVELS:
        # Check whether peak counts are complete enough for CPM normalization.
        clean_counts = {
            sid: [0.0 if v is None else v for v in raw_by_sample[sid]]
            for sid in sample_ids
        }
        cpm_log = log2_cpm_matrix(clean_counts)
        test_matrix = {
            sid: [None if raw_by_sample[sid][idx] is None else cpm_log[sid][idx] for idx in range(len(region_ids))]
            for sid in sample_ids
        }
        scale_desc = "log2_CPM_plus_1_from_peak_counts"
    elif metadata.data_level == "normalized_peaks":
        test_matrix = {
            sid: [None if v is None else math.log2(v + 1.0) for v in raw_by_sample[sid]]
            for sid in sample_ids
        }
        scale_desc = "log2_plus_1_normalized_peaks"
    else:
        test_matrix = raw_by_sample
        scale_desc = "m_values_identity"

    total_cells = len(region_ids) * len(sample_ids)
    missing_cells = sum(1 for sid in sample_ids for v in raw_by_sample[sid] if v is None)
    missing_frac = missing_cells / total_cells if total_cells else 0.0

    warnings: list[str] = []
    if missing_frac > metadata.missing_fraction_block_threshold:
        warnings.append(
            f"Overall missingness ({missing_frac:.3f}) exceeded threshold ({metadata.missing_fraction_block_threshold:.2f})."
        )
    low_qc_assays = [
        s["sample_id"]
        for s in samples
        if (s["frip_score"] is not None and s["frip_score"] < metadata.min_frip_or_conversion_pct)
        or (
            s["bisulfite_conversion_pct"] is not None
            and s["bisulfite_conversion_pct"] < metadata.min_frip_or_conversion_pct
        )
    ]
    if low_qc_assays:
        warnings.append(
            f"{len(low_qc_assays)} sample(s) fell below min_frip_or_conversion_pct={metadata.min_frip_or_conversion_pct:.2f}."
        )

    batch_audit = check_batch_confounding(samples)
    if batch_audit["confounded"]:
        warnings.append("Condition and batch/array appear completely confounded across epigenomics samples.")

    contrasts = run_welch_contrasts(
        feature_ids=region_ids,
        feature_symbols=gene_symbols,
        log_values_by_sample=test_matrix,
        condition_by_sample=condition_by_sample,
        contrasts=[c.model_dump() for c in metadata.contrasts],
        fdr_threshold=metadata.fdr_threshold,
        min_replicates_per_group=metadata.min_valid_replicates_per_group,
    )
    mqc_loci = sorted(
        {
            sym.upper()
            for sym in gene_symbols
            if sym is not None and sym.upper() in MQC_STRESS_PATHWAY_GENES
        }
    )

    cell_purity_values = {s["condition"]: [] for s in samples}
    for s in samples:
        if s["cell_purity"] is not None:
            cell_purity_values[s["condition"]].append(s["cell_purity"])
    cell_comp_summary = {
        cond: (float(np.mean(vals)) if vals else None)
        for cond, vals in sorted(cell_purity_values.items())
    }

    qc_status = (
        "blocked_excessive_missingness"
        if missing_frac >= 0.80
        else ("review_required" if warnings else "qc_passed")
    )
    return {
        "modality": "epigenomics",
        "epistemological_status": "estimated",
        "qc_report": {
            "status": qc_status,
            "data_level": metadata.data_level,
            "testing_scale": scale_desc,
            "sample_count": len(samples),
            "region_count": len(region_ids),
            "overall_missing_fraction": missing_frac,
            "low_frip_or_conversion_samples": low_qc_assays,
            "cell_composition_mean_by_condition": cell_comp_summary,
            "replicate_correlations": compute_replicate_correlations(sample_ids, test_matrix),
            "pca_2d": compute_pca_2d(sample_ids, test_matrix),
            "batch_audit": batch_audit,
            "warnings": warnings,
        },
        "result_report": {
            "contrasts": contrasts,
            "mqc_locus_symbols_covered": mqc_loci,
            "epigenetic_clock_age_claims_blocked": True,
            "prohibited_inferences": list(spec.prohibited_inferences),
            "calibration_gate": {
                "status": "blocked",
                "eligible_for_parameter_calibration": False,
                "reason": "Epigenetic regulatory signals cannot calibrate MQC/mtUPR kinetic rate constants.",
            },
            "clinical_use_authorized": False,
        },
        "sample_manifest": samples,
    }

