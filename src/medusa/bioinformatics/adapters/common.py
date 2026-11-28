"""Shared parsing, statistical testing, QC diagnostics, and PCA helpers for Etapa 7 omics adapters."""

from __future__ import annotations

import csv
import io
import math
from typing import Any

import numpy as np
from scipy.stats import pearsonr, spearmanr, ttest_ind

from medusa.bioinformatics.catalog import MODALITY_BY_ID, OmicsModalitySpec

MISSING_TOKENS: frozenset[str] = frozenset({"", "NA", "NAN", "NULL", "NONE", "N/A", "."})

MQC_STRESS_PATHWAY_GENES: frozenset[str] = frozenset(
    {
        "OMA1",
        "DELE1",
        "EIF2AK1",
        "ATF4",
        "DDIT3",
        "ATF3",
        "ASNS",
        "CHAC1",
        "SLC7A11",
        "TRIB3",
        "ATF5",
        "HSPD1",
        "HSPE1",
        "HSPA9",
        "LONP1",
        "CLPP",
        "DNAJA3",
        "GDF15",
        "PINK1",
        "PRKN",
        "POLG",
        "TFAM",
        "OPA1",
        "MFN1",
        "MFN2",
    }
)


def validate_modality_adapter_metadata(
    modality_id: str,
    metadata: Any,
    *,
    tabular_data_levels: tuple[str, ...],
) -> OmicsModalitySpec:
    """Validate common modality metadata against the catalog spec and tabular adapter constraints."""
    spec = MODALITY_BY_ID[modality_id]
    if metadata.data_level not in spec.valid_data_levels:
        raise ValueError(
            f"Invalid data_level '{metadata.data_level}' for {modality_id}. Allowed: {list(spec.valid_data_levels)}"
        )
    if metadata.data_level not in tabular_data_levels:
        raise ValueError(
            f"{modality_id} adapter requires a processed tabular data_level "
            f"({', '.join(tabular_data_levels)}); raw upstream artifacts use manifest intake."
        )
    if metadata.feature_namespace not in spec.feature_namespaces:
        raise ValueError(
            f"Unsupported feature_namespace '{metadata.feature_namespace}' for {modality_id}. "
            f"Allowed: {list(spec.feature_namespaces)}"
        )
    missing_refs = [f for f in spec.required_reference_fields if not metadata.reference_metadata.get(f)]
    if missing_refs:
        raise ValueError(f"Missing required reference_metadata fields for {modality_id}: {', '.join(missing_refs)}")
    return spec


def validate_contrast_conditions(
    contrasts: list[Any],
    available_conditions: set[str],
    manifest_label: str,
) -> None:
    """Ensure every contrast condition exists in the biological sample/specimen manifest."""
    for contrast in contrasts:
        if (
            contrast.numerator_condition not in available_conditions
            or contrast.denominator_condition not in available_conditions
        ):
            raise ValueError(
                f"Contrast '{contrast.contrast_id}' references a condition missing from {manifest_label}"
            )


def read_delimited_rows(data: bytes, label: str) -> tuple[list[str], list[dict[str, str]]]:
    """Parse UTF-8 CSV or TSV bytes into normalized header list and row dicts."""
    if not data:
        raise ValueError(f"{label} cannot be empty")
    text = data.decode("utf-8-sig", errors="strict")
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        raise ValueError(f"{label} must contain a header row and at least one data row")
    first_line = lines[0]
    delimiter = "\t" if first_line.count("\t") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValueError(f"{label} has no readable column headers")
    headers = [h.strip() for h in reader.fieldnames]
    if len(set(headers)) != len(headers):
        raise ValueError(f"{label} contains duplicate column headers")
    rows: list[dict[str, str]] = []
    for raw in reader:
        cleaned = {
            (k.strip() if k is not None else ""): (v.strip() if v is not None else "")
            for k, v in raw.items()
            if k is not None
        }
        rows.append(cleaned)
    return headers, rows


def parse_optional_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    token = raw.strip()
    if not token or token.upper() in MISSING_TOKENS:
        return None
    val = float(token)
    if not math.isfinite(val):
        raise ValueError(f"Non-finite numeric value encountered: {raw!r}")
    return val


def benjamini_hochberg(pvalues: list[float]) -> list[float]:
    """Compute Benjamini-Hochberg FDR adjusted p-values preserving input order."""
    n = len(pvalues)
    if n == 0:
        return []
    indexed = sorted(enumerate(pvalues), key=lambda item: item[1])
    adjusted = [1.0] * n
    running_min = 1.0
    for rank_idx in range(n - 1, -1, -1):
        orig_idx, pval = indexed[rank_idx]
        candidate = min(1.0, pval * n / float(rank_idx + 1))
        running_min = min(running_min, candidate)
        adjusted[orig_idx] = running_min
    return adjusted


def compute_replicate_correlations(
    sample_ids: list[str],
    values_by_sample: dict[str, list[float | None]],
) -> dict[str, Any]:
    """Compute pairwise Pearson correlations over co-observed features across samples."""
    pair_corrs: list[float] = []
    min_pair: dict[str, Any] | None = None
    for i in range(len(sample_ids)):
        for j in range(i + 1, len(sample_ids)):
            s1, s2 = sample_ids[i], sample_ids[j]
            v1_raw = values_by_sample[s1]
            v2_raw = values_by_sample[s2]
            pairs = [
                (a, b) for a, b in zip(v1_raw, v2_raw)
                if a is not None and b is not None and math.isfinite(a) and math.isfinite(b)
            ]
            if len(pairs) < 3:
                continue
            x = np.asarray([p[0] for p in pairs], dtype=float)
            y = np.asarray([p[1] for p in pairs], dtype=float)
            if float(np.std(x)) == 0.0 or float(np.std(y)) == 0.0:
                continue
            r_val = float(pearsonr(x, y).statistic)
            if math.isfinite(r_val):
                pair_corrs.append(r_val)
                if min_pair is None or r_val < min_pair["pearson_r"]:
                    min_pair = {"sample_a": s1, "sample_b": s2, "pearson_r": r_val, "shared_features": len(pairs)}
    return {
        "evaluated_sample_pairs": len(pair_corrs),
        "median_pairwise_pearson_r": float(np.median(pair_corrs)) if pair_corrs else None,
        "min_pairwise_pearson_r": float(min(pair_corrs)) if pair_corrs else None,
        "lowest_correlation_pair": min_pair,
    }


def check_batch_confounding(samples: list[dict[str, Any]]) -> dict[str, Any]:
    """Audit whether experimental conditions are completely confounded across batches."""
    from collections import defaultdict

    batches = {s.get("batch") for s in samples if s.get("batch")}
    if not batches:
        return {"batch_metadata_present": False, "confounded": False, "batches": []}
    if len(batches) == 1:
        return {"batch_metadata_present": True, "confounded": False, "batches": sorted(batches)}
    cond_to_batches: dict[str, set[str]] = defaultdict(set)
    for sample in samples:
        if sample.get("batch"):
            cond_to_batches[sample["condition"]].add(sample["batch"])
    shared_batches = set.intersection(*cond_to_batches.values()) if cond_to_batches else set()
    return {
        "batch_metadata_present": True,
        "confounded": len(shared_batches) == 0 and len(cond_to_batches) > 1,
        "batches": sorted(batches),
        "conditions_by_batch": {k: sorted(v) for k, v in sorted(cond_to_batches.items())},
    }


def compute_pca_2d(
    sample_ids: list[str],
    values_by_sample: dict[str, list[float | None]],
) -> dict[str, Any]:
    """Compute descriptive 2D PCA coordinates and explained variance ratio via numpy SVD."""
    if len(sample_ids) < 2:
        return {"status": "skipped_fewer_than_2_samples"}
    n_features = len(values_by_sample[sample_ids[0]])
    if n_features < 2:
        return {"status": "skipped_fewer_than_2_features"}

    raw_mat = np.full((n_features, len(sample_ids)), np.nan, dtype=float)
    for col_idx, sid in enumerate(sample_ids):
        col = values_by_sample[sid]
        for row_idx, val in enumerate(col):
            if val is not None and math.isfinite(val):
                raw_mat[row_idx, col_idx] = val

    complete_mask = ~np.isnan(raw_mat).any(axis=1)
    complete_count = int(np.sum(complete_mask))
    imputed_used = False
    if complete_count >= 2:
        mat = raw_mat[complete_mask]
    else:
        # Mean-impute within feature row strictly for exploratory PCA visualization.
        keep_mask = np.sum(~np.isnan(raw_mat), axis=1) >= 2
        if int(np.sum(keep_mask)) < 2:
            return {"status": "skipped_insufficient_complete_features", "complete_feature_count": complete_count}
        mat = raw_mat[keep_mask].copy()
        row_means = np.nanmean(mat, axis=1)
        nan_rows, nan_cols = np.where(np.isnan(mat))
        mat[nan_rows, nan_cols] = row_means[nan_rows]
        imputed_used = True

    row_stds = np.std(mat, axis=1)
    var_mask = row_stds > 1e-12
    if int(np.sum(var_mask)) < 2:
        return {"status": "skipped_zero_variance_features"}
    mat = mat[var_mask]
    centered = mat - np.mean(mat, axis=1, keepdims=True)
    # Transpose to (n_samples, n_features)
    x = centered.T
    _, s_vals, _ = np.linalg.svd(x, full_matrices=False)
    total_var = float(np.sum(s_vals**2))
    if total_var <= 0.0:
        return {"status": "skipped_zero_total_variance"}
    u_mat, _, _ = np.linalg.svd(x, full_matrices=False)
    scores = u_mat * s_vals
    evr = (s_vals**2) / total_var
    coords = {
        sid: {
            "pc1": float(scores[idx, 0]),
            "pc2": float(scores[idx, 1]) if scores.shape[1] > 1 else 0.0,
        }
        for idx, sid in enumerate(sample_ids)
    }
    return {
        "status": "computed",
        "complete_feature_count": complete_count,
        "pca_feature_count": int(mat.shape[0]),
        "row_mean_imputed_for_pca_only": imputed_used,
        "pc1_explained_variance_ratio": float(evr[0]),
        "pc2_explained_variance_ratio": float(evr[1]) if len(evr) > 1 else 0.0,
        "sample_coordinates": coords,
    }


def run_welch_contrasts(
    *,
    feature_ids: list[str],
    feature_symbols: list[str | None],
    log_values_by_sample: dict[str, list[float | None]],
    condition_by_sample: dict[str, str],
    contrasts: list[dict[str, str]],
    fdr_threshold: float,
    min_replicates_per_group: int = 2,
) -> dict[str, Any]:
    """Run two-sided Welch t-tests + BH FDR on log2 abundance matrices for declared contrasts."""
    results_by_contrast: dict[str, Any] = {}
    for contrast in contrasts:
        cid = contrast["contrast_id"]
        num_cond = contrast["numerator_condition"]
        den_cond = contrast["denominator_condition"]
        num_samples = [sid for sid, cond in condition_by_sample.items() if cond == num_cond]
        den_samples = [sid for sid, cond in condition_by_sample.items() if cond == den_cond]
        if len(num_samples) < min_replicates_per_group or len(den_samples) < min_replicates_per_group:
            results_by_contrast[cid] = {
                "contrast_id": cid,
                "status": "blocked_insufficient_replicates",
                "numerator_condition": num_cond,
                "denominator_condition": den_cond,
                "numerator_sample_count": len(num_samples),
                "denominator_sample_count": len(den_samples),
                "tested_feature_count": 0,
            }
            continue

        tested_indices: list[int] = []
        raw_pvalues: list[float] = []
        prelim_rows: list[dict[str, Any]] = []
        for idx, fid in enumerate(feature_ids):
            vals_num = [
                v for v in (log_values_by_sample[s][idx] for s in num_samples)
                if v is not None and math.isfinite(v)
            ]
            vals_den = [
                v for v in (log_values_by_sample[s][idx] for s in den_samples)
                if v is not None and math.isfinite(v)
            ]
            if len(vals_num) < min_replicates_per_group or len(vals_den) < min_replicates_per_group:
                continue
            mean_num = float(np.mean(vals_num))
            mean_den = float(np.mean(vals_den))
            std_num = float(np.std(vals_num, ddof=1))
            std_den = float(np.std(vals_den, ddof=1))
            if std_num == 0.0 and std_den == 0.0:
                t_stat = 0.0
                pval = 1.0 if abs(mean_num - mean_den) < 1e-12 else 0.0
            else:
                res = ttest_ind(vals_num, vals_den, equal_var=False)
                t_stat = float(res.statistic) if math.isfinite(float(res.statistic)) else 0.0
                pval = float(res.pvalue) if math.isfinite(float(res.pvalue)) else 1.0
            tested_indices.append(idx)
            raw_pvalues.append(pval)
            prelim_rows.append(
                {
                    "feature_id": fid,
                    "feature_symbol": feature_symbols[idx],
                    "mean_numerator_log2": mean_num,
                    "mean_denominator_log2": mean_den,
                    "log2_fold_change": mean_num - mean_den,
                    "welch_t_statistic": t_stat,
                    "pvalue": pval,
                    "n_numerator": len(vals_num),
                    "n_denominator": len(vals_den),
                }
            )

        padj_list = benjamini_hochberg(raw_pvalues)
        sig_rows: list[dict[str, Any]] = []
        up_count = 0
        down_count = 0
        for row, padj in zip(prelim_rows, padj_list):
            row["padj"] = padj
            row["significant"] = padj < fdr_threshold
            if row["significant"]:
                sig_rows.append(row)
                if row["log2_fold_change"] > 0:
                    up_count += 1
                elif row["log2_fold_change"] < 0:
                    down_count += 1

        ranked = sorted(prelim_rows, key=lambda r: (r["padj"], -abs(r["log2_fold_change"]), r["feature_id"]))
        results_by_contrast[cid] = {
            "contrast_id": cid,
            "status": "completed",
            "method": "Welch_two_sample_t_test_on_log2_with_BH_FDR",
            "numerator_condition": num_cond,
            "denominator_condition": den_cond,
            "numerator_sample_count": len(num_samples),
            "denominator_sample_count": len(den_samples),
            "tested_feature_count": len(prelim_rows),
            "skipped_missing_feature_count": len(feature_ids) - len(prelim_rows),
            "fdr_threshold": fdr_threshold,
            "significant_feature_count": len(sig_rows),
            "upregulated_count": up_count,
            "downregulated_count": down_count,
            "top_features": ranked[:25],
        }
    return results_by_contrast


def log2_cpm_matrix(counts_by_unit: dict[str, list[float]]) -> dict[str, list[float | None]]:
    """Compute log2(CPM + 1) profiles for arbitrary biological sample or pseudobulk units."""
    out: dict[str, list[float | None]] = {}
    for unit_id, counts in counts_by_unit.items():
        lib_size = float(sum(counts))
        if lib_size <= 0.0:
            out[unit_id] = [0.0 for _ in counts]
        else:
            out[unit_id] = [math.log2((c / lib_size) * 1_000_000.0 + 1.0) for c in counts]
    return out


def compute_lcms_pooled_qc_and_blanks(
    *,
    feature_ids: list[str],
    feature_labels: list[str],
    raw_by_sample: dict[str, list[float | None]],
    bio_ids: list[str],
    qc_samples: list[dict[str, Any]],
    blank_ids: list[str],
    qc_rsd_threshold: float,
    blank_ratio_threshold: float,
    min_pooled_qc_injections: int,
    feature_label_key: str = "feature_name",
) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Audit Pooled QC RSD, injection-order drift, and extraction blank carryover for LC-MS matrices."""
    warnings: list[str] = []
    qc_ids = [s["sample_id"] for s in qc_samples]
    if len(qc_ids) < min_pooled_qc_injections:
        warnings.append(
            f"Only {len(qc_ids)} pooled_qc injections supplied (< min_pooled_qc_injections={min_pooled_qc_injections})."
        )

    qc_rsds: list[float] = []
    flagged_high_rsd: list[dict[str, Any]] = []
    if len(qc_ids) >= 2:
        for idx, fid in enumerate(feature_ids):
            q_vals = [
                raw_by_sample[sid][idx]
                for sid in qc_ids
                if raw_by_sample[sid][idx] is not None and raw_by_sample[sid][idx] > 0
            ]
            if len(q_vals) < 2:
                continue
            mean_q = float(np.mean(q_vals))
            if mean_q <= 0.0:
                continue
            rsd = float(np.std(q_vals, ddof=1) / mean_q)
            qc_rsds.append(rsd)
            if rsd > qc_rsd_threshold:
                flagged_high_rsd.append({"feature_id": fid, feature_label_key: feature_labels[idx], "pooled_qc_rsd": rsd})

    qc_with_order = sorted(
        [s for s in qc_samples if s.get("injection_order") is not None],
        key=lambda x: x["injection_order"],
    )
    drift_rho: float | None = None
    drift_pval: float | None = None
    order_pairs: list[tuple[float, float]] = []
    for sample_item in qc_with_order:
        obs_qc = [v for v in raw_by_sample[sample_item["sample_id"]] if v is not None]
        if obs_qc:
            order_pairs.append((float(sample_item["injection_order"]), float(np.median(obs_qc))))
    if len(order_pairs) >= 3:
        medians = [item[1] for item in order_pairs]
        if len(set(medians)) > 1:
            sr = spearmanr([item[0] for item in order_pairs], medians)
            drift_rho = float(sr.statistic) if math.isfinite(float(sr.statistic)) else None
            drift_pval = float(sr.pvalue) if math.isfinite(float(sr.pvalue)) else None

    blank_flagged: list[dict[str, Any]] = []
    if blank_ids:
        for idx, fid in enumerate(feature_ids):
            b_vals = [raw_by_sample[sid][idx] for sid in blank_ids if raw_by_sample[sid][idx] is not None]
            bio_vals = [raw_by_sample[sid][idx] for sid in bio_ids if raw_by_sample[sid][idx] is not None]
            if not b_vals or not bio_vals:
                continue
            mean_b = float(np.mean(b_vals))
            mean_bio = float(np.mean(bio_vals))
            if mean_bio > 0.0 and (mean_b / mean_bio) > blank_ratio_threshold:
                blank_flagged.append(
                    {
                        "feature_id": fid,
                        feature_label_key: feature_labels[idx],
                        "blank_to_biological_ratio": mean_b / mean_bio,
                    }
                )
    if blank_flagged:
        warnings.append(
            f"{len(blank_flagged)} feature(s) exceeded blank_ratio_threshold={blank_ratio_threshold:.2f}."
        )

    passing_fraction = (sum(1 for r in qc_rsds if r <= qc_rsd_threshold) / len(qc_rsds)) if qc_rsds else None
    if passing_fraction is not None and passing_fraction < 0.70:
        warnings.append(f"Fewer than 70% of evaluated features passed pooled_qc_rsd <= {qc_rsd_threshold:.2f}.")

    qc_audit = {
        "rsd_threshold": qc_rsd_threshold,
        "evaluated_feature_count": len(qc_rsds),
        "median_qc_rsd": float(np.median(qc_rsds)) if qc_rsds else None,
        "features_passing_rsd_fraction": passing_fraction,
        "flagged_high_rsd_features": flagged_high_rsd[:25],
        "injection_order_spearman_rho": drift_rho,
        "injection_order_pvalue": drift_pval,
    }
    blank_audit = {
        "blank_ratio_threshold": blank_ratio_threshold,
        "flagged_feature_count": len(blank_flagged),
        "flagged_features": blank_flagged[:25],
    }
    return qc_audit, blank_audit, warnings


def parse_manifest_csv(
    data: bytes,
    *,
    label: str,
    required_cols: tuple[str, ...],
    id_col: str = "sample_id",
    min_rows: int = 2,
) -> tuple[list[str], list[dict[str, str]]]:
    """Parse manifest CSV/TSV checking required columns, uniqueness on id_col, and minimum rows."""
    headers, rows = read_delimited_rows(data, label)
    missing = sorted(set(required_cols) - set(headers))
    if missing:
        raise ValueError(f"{label} missing required columns: {', '.join(missing)}")
    seen_ids: set[str] = set()
    for row in rows:
        for req in required_cols:
            if not (row.get(req) or "").strip():
                raise ValueError(f"{label} has empty value in required column '{req}'")
        ident = row[id_col].strip()
        if ident in seen_ids:
            raise ValueError(f"duplicate {id_col} in {label}: {ident}")
        seen_ids.add(ident)
    if len(rows) < min_rows:
        raise ValueError(f"{label} requires at least {min_rows} rows")
    return headers, rows


def rows_to_csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    """Serialize tabular headers and rows to deterministic UTF-8 CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")
