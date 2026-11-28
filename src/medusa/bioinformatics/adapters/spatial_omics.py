"""Spatial Omics QC, spatial Moran's I summary & specimen-level pseudobulk contrast adapter."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np

from medusa.bioinformatics.adapters.common import (
    check_batch_confounding,
    log2_cpm_matrix,
    parse_manifest_csv,
    parse_optional_float,
    read_delimited_rows,
    rows_to_csv_bytes,
    run_welch_contrasts,
    validate_contrast_conditions,
    validate_modality_adapter_metadata,
)
from medusa.bioinformatics.contracts import SpatialOmicsAnalysisMetadata

_TABULAR_LEVELS = ("spot_or_cell_counts", "registered_spatial_expression", "niche_segmented_table")


def _parse_spatial_manifest(data: bytes) -> list[dict[str, Any]]:
    _, rows = parse_manifest_csv(
        data,
        label="spatial_manifest_file",
        required_cols=("spot_id", "donor_or_subject_id", "condition", "x", "y", "niche"),
        id_col="spot_id",
        min_rows=4,
    )
    spots: list[dict[str, Any]] = []
    for row in rows:
        x_val = parse_optional_float(row.get("x"))
        y_val = parse_optional_float(row.get("y"))
        if x_val is None or y_val is None:
            raise ValueError(f"Spot '{row['spot_id']}' missing numeric x/y coordinates")
        in_tissue_raw = (row.get("in_tissue") or "1").strip().lower()
        in_tissue = in_tissue_raw not in {"0", "false", "no", "n"}
        fid_raw = (row.get("fiducial_aligned") or "1").strip().lower()
        fiducial_aligned = fid_raw not in {"0", "false", "no", "n"}
        spots.append(
            {
                "spot_id": row["spot_id"].strip(),
                "donor_or_subject_id": (row.get("specimen_id") or row["donor_or_subject_id"]).strip(),
                "condition": row["condition"].strip(),
                "niche": row["niche"].strip(),
                "x": x_val,
                "y": y_val,
                "batch": (row.get("batch") or "").strip() or None,
                "in_tissue": in_tissue,
                "fiducial_aligned": fiducial_aligned,
                "total_counts": parse_optional_float(row.get("total_counts")),
                "detected_features": parse_optional_float(row.get("detected_features")),
                "pct_mt": parse_optional_float(row.get("pct_mt")),
            }
        )
    return spots


def _compute_descriptive_knn_morans_i(
    *,
    retained_spots: list[dict[str, Any]],
    feature_ids: list[str],
    spot_matrix: np.ndarray,
    k_neighbors: int,
) -> list[dict[str, Any]]:
    """Compute descriptive global Moran's I across k-NN spatial graph (never used as p-value)."""
    n_spots = len(retained_spots)
    if n_spots < 4 or n_spots > 2000 or not feature_ids:
        return []
    k = min(k_neighbors, n_spots - 1)
    coords = np.asarray([[s["x"], s["y"]] for s in retained_spots], dtype=float)
    dists = np.linalg.norm(coords[:, None, :] - coords[None, :, :], axis=2)
    np.fill_diagonal(dists, np.inf)
    nn_idx = np.argsort(dists, axis=1)[:, :k]
    w = np.zeros((n_spots, n_spots), dtype=float)
    row_idx = np.arange(n_spots)[:, None]
    w[row_idx, nn_idx] = 1.0 / float(k)
    s0 = float(np.sum(w))
    if s0 <= 0.0:
        return []

    variances = np.var(spot_matrix, axis=1)
    top_indices = np.argsort(-variances)[:10]
    summaries: list[dict[str, Any]] = []
    for f_idx in top_indices:
        vals = spot_matrix[f_idx]
        z = vals - float(np.mean(vals))
        denom = float(np.dot(z, z))
        if denom <= 1e-12:
            continue
        num = float(z @ (w @ z))
        moran_i = (n_spots / s0) * (num / denom)
        summaries.append({"feature_id": feature_ids[int(f_idx)], "morans_i": float(moran_i)})
    return summaries


def execute_spatial_omics_adapter(
    *,
    metadata: SpatialOmicsAnalysisMetadata,
    spatial_manifest_bytes: bytes,
    spot_counts_bytes: bytes,
) -> dict[str, Any]:
    """QC spatial spots, aggregate to biological specimen-niche pseudobulk, and block spot pseudoreplication."""
    spec = validate_modality_adapter_metadata("spatial_omics", metadata, tabular_data_levels=_TABULAR_LEVELS)
    spots = _parse_spatial_manifest(spatial_manifest_bytes)
    spot_ids = [s["spot_id"] for s in spots]
    validate_contrast_conditions(
        metadata.contrasts,
        {s["condition"] for s in spots},
        "spatial_manifest_file",
    )

    headers, rows = read_delimited_rows(spot_counts_bytes, "spot_counts_file")
    id_col = "gene_id" if "gene_id" in headers else ("feature_id" if "feature_id" in headers else "")
    if not id_col:
        raise ValueError("spot_counts_file must include a 'gene_id' or 'feature_id' column")
    missing_spots = [sid for sid in spot_ids if sid not in headers]
    if missing_spots:
        raise ValueError(f"spot_counts_file missing spot columns: {', '.join(missing_spots[:10])}")

    feature_ids: list[str] = []
    feature_symbols: list[str | None] = []
    seen_features: set[str] = set()
    matrix_cols: list[list[float]] = []

    for row in rows:
        fid = row[id_col].strip()
        if not fid or fid in seen_features:
            raise ValueError(f"Invalid or duplicate feature id in spot_counts_file: {fid!r}")
        seen_features.add(fid)
        feature_ids.append(fid)
        feature_symbols.append((row.get("gene_symbol") or fid).strip())
        vec: list[float] = []
        for sid in spot_ids:
            val = parse_optional_float(row.get(sid))
            if val is None:
                val = 0.0
            if val < 0.0:
                raise ValueError(f"Negative spatial count/expression not permitted for {fid}/{sid}: {val}")
            vec.append(val)
        matrix_cols.append(vec)

    if len(feature_ids) < 2:
        raise ValueError("Spatial omics matrix requires at least 2 features")

    spot_mat = np.asarray(matrix_cols, dtype=float)  # (n_features, n_spots)
    computed_totals = np.sum(spot_mat, axis=0)
    computed_detected = np.sum(spot_mat > 0.0, axis=0)

    filter_reasons: dict[str, int] = defaultdict(int)
    retained_indices: list[int] = []
    in_tissue_totals: list[float] = []
    out_tissue_totals: list[float] = []

    for idx, spot in enumerate(spots):
        total = spot["total_counts"] if spot["total_counts"] is not None else float(computed_totals[idx])
        detected = spot["detected_features"] if spot["detected_features"] is not None else float(computed_detected[idx])
        if spot["in_tissue"]:
            in_tissue_totals.append(total)
        else:
            out_tissue_totals.append(total)
        reason: str | None = None
        if not spot["in_tissue"]:
            reason = "out_of_tissue"
        elif not spot["fiducial_aligned"]:
            reason = "fiducial_unaligned"
        elif total < metadata.min_counts_per_spot:
            reason = "low_counts"
        elif detected < metadata.min_features_per_spot:
            reason = "low_detected_features"
        elif spot["pct_mt"] is not None and spot["pct_mt"] > metadata.max_pct_mt:
            reason = "high_pct_mt"
        if reason is not None:
            filter_reasons[reason] += 1
            continue
        retained_indices.append(idx)

    leakage_ratio = (
        float(np.median(out_tissue_totals)) / float(np.median(in_tissue_totals))
        if (out_tissue_totals and in_tissue_totals and np.median(in_tissue_totals) > 0)
        else None
    )

    retained_spots = [spots[i] for i in retained_indices]
    retained_mat = spot_mat[:, retained_indices] if retained_indices else np.zeros((len(feature_ids), 0), dtype=float)

    # Aggregate strictly to biological (donor_or_subject_id, niche) specimen pseudobulk pools.
    groups: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for local_idx, spot in enumerate(retained_spots):
        if metadata.target_niches and spot["niche"] not in metadata.target_niches:
            continue
        groups[(spot["donor_or_subject_id"], spot["condition"], spot["niche"])].append(local_idx)

    eligible_groups: dict[tuple[str, str, str], np.ndarray] = {}
    excluded_low_spot_pools: list[dict[str, Any]] = []
    for key_tuple, local_indices in sorted(groups.items()):
        if len(local_indices) < metadata.min_spots_per_donor_niche:
            excluded_low_spot_pools.append(
                {
                    "donor_or_subject_id": key_tuple[0],
                    "condition": key_tuple[1],
                    "niche": key_tuple[2],
                    "retained_spots": len(local_indices),
                }
            )
            continue
        eligible_groups[key_tuple] = np.sum(retained_mat[:, local_indices], axis=1)

    pool_keys = [f"{d}::{n}" for (d, _, n) in eligible_groups]
    derived_rows = []
    if eligible_groups:
        ordered = list(eligible_groups.keys())
        for f_idx, fid in enumerate(feature_ids):
            derived_rows.append([fid, *[int(round(eligible_groups[k][f_idx])) for k in ordered]])
    derived_csv_bytes = rows_to_csv_bytes(["gene_id", *pool_keys], derived_rows) if derived_rows else b""

    niches_present = sorted({k[2] for k in eligible_groups})
    niche_results: dict[str, Any] = {}
    for niche in niches_present:
        niche_keys = [k for k in eligible_groups if k[2] == niche]
        counts_by_donor = {k[0]: eligible_groups[k].tolist() for k in niche_keys}
        cond_by_donor = {k[0]: k[1] for k in niche_keys}
        log2_cpm_by_donor = log2_cpm_matrix(counts_by_donor)
        donors_by_cond: dict[str, set[str]] = defaultdict(set)
        for d, c, _ in niche_keys:
            donors_by_cond[c].add(d)
        niche_results[niche] = {
            "niche": niche,
            "statistical_unit": "donor_or_subject_id",
            "pseudoreplication_prevented": True,
            "donors_per_condition": {c: len(ds) for c, ds in sorted(donors_by_cond.items())},
            "contrasts": run_welch_contrasts(
                feature_ids=feature_ids,
                feature_symbols=feature_symbols,
                log_values_by_sample=log2_cpm_by_donor,
                condition_by_sample=cond_by_donor,
                contrasts=[c.model_dump() for c in metadata.contrasts],
                fdr_threshold=metadata.fdr_threshold,
                min_replicates_per_group=metadata.min_donors_per_condition,
            ),
        }

    donor_summary_by_id: dict[str, dict[str, Any]] = {}
    for s in retained_spots:
        did = s["donor_or_subject_id"]
        if did not in donor_summary_by_id:
            donor_summary_by_id[did] = {
                "sample_id": did,
                "donor_or_subject_id": did,
                "condition": s["condition"],
                "batch": s["batch"],
            }
    donor_manifest_summary = [donor_summary_by_id[k] for k in sorted(donor_summary_by_id)]
    batch_audit = check_batch_confounding(donor_manifest_summary)

    warnings: list[str] = []
    if leakage_ratio is not None and leakage_ratio > 0.25:
        warnings.append(
            f"Out-of-tissue vs in-tissue median count ratio ({leakage_ratio:.3f}) suggests spot diffusion/bleeding."
        )
    if excluded_low_spot_pools:
        warnings.append(
            f"{len(excluded_low_spot_pools)} donor-niche pool(s) excluded (< min_spots_per_donor_niche={metadata.min_spots_per_donor_niche})."
        )
    if batch_audit["confounded"]:
        warnings.append("Donor condition and batch appear confounded across spatial specimens.")
    if not eligible_groups:
        warnings.append("No donor-niche pool satisfied min_spots_per_donor_niche.")

    morans_summary = (
        _compute_descriptive_knn_morans_i(
            retained_spots=retained_spots,
            feature_ids=feature_ids,
            spot_matrix=retained_mat,
            k_neighbors=metadata.knn_neighbors,
        )
        if retained_indices
        else []
    )

    qc_status = (
        "blocked_no_eligible_specimen_niche_pools"
        if not eligible_groups
        else ("review_required" if warnings else "qc_passed")
    )
    return {
        "modality": "spatial_omics",
        "epistemological_status": "estimated",
        "derived_spatial_pseudobulk_counts_bytes": derived_csv_bytes or None,
        "qc_report": {
            "status": qc_status,
            "data_level": metadata.data_level,
            "raw_spot_count": len(spots),
            "retained_spot_count": len(retained_spots),
            "filtered_spot_count": len(spots) - len(retained_spots),
            "filter_reason_counts": dict(filter_reasons),
            "feature_count": len(feature_ids),
            "out_of_tissue_to_in_tissue_median_ratio": leakage_ratio,
            "eligible_donor_niche_pools": len(eligible_groups),
            "excluded_low_spot_pools": excluded_low_spot_pools,
            "descriptive_knn_morans_i": morans_summary,
            "descriptive_spatial_autocorrelation_only": True,
            "batch_audit": batch_audit,
            "warnings": warnings,
        },
        "result_report": {
            "statistical_unit": "donor_or_subject_id",
            "pseudoreplication_prevented": True,
            "normalization_for_donor_testing": "log2(CPM+1)_from_summed_specimen_niche_spots",
            "niche_results": niche_results,
            "paracrine_causality_inferred": False,
            "prohibited_inferences": list(spec.prohibited_inferences),
            "calibration_gate": {
                "status": "blocked",
                "eligible_for_parameter_calibration": False,
                "reason": "Spatial neighborhood co-expression is associational and does not calibrate kinetic/causal tissue models.",
            },
            "clinical_use_authorized": False,
        },
        "sample_manifest": donor_manifest_summary,
    }

