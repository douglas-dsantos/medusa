"""Quantitative Proteomics (LC-MS/MS LFQ / DIA / TMT) adapter & QC engine (Etapa 7 / Marco 3)."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

import numpy as np
from scipy.stats import spearmanr

from medusa.bioinformatics.adapters.common import (
    check_batch_confounding,
    compute_pca_2d,
    compute_replicate_correlations,
    parse_optional_float,
    read_delimited_rows,
    run_welch_contrasts,
)
from medusa.bioinformatics.catalog import MODALITY_BY_ID
from medusa.bioinformatics.contracts import ProteomicsAnalysisMetadata

MQC_PROTEOSTASIS_SYMBOLS: frozenset[str] = frozenset(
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
    }
)


def _parse_sample_manifest(data: bytes) -> list[dict[str, Any]]:
    headers, rows = read_delimited_rows(data, "sample_manifest_file")
    required = {"sample_id", "condition", "biological_replicate_id"}
    missing = sorted(required - set(headers))
    if missing:
        raise ValueError(f"sample_manifest_file missing required columns: {', '.join(missing)}")
    samples: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for row in rows:
        sid = row["sample_id"]
        cond = row["condition"]
        rep = row["biological_replicate_id"]
        if not sid or not cond or not rep:
            raise ValueError("sample_id, condition, and biological_replicate_id must be non-empty")
        if sid in seen_ids:
            raise ValueError(f"duplicate sample_id in sample_manifest_file: {sid}")
        seen_ids.add(sid)
        samples.append(
            {
                "sample_id": sid,
                "condition": cond,
                "biological_replicate_id": rep,
                "donor_or_subject_id": row.get("donor_or_subject_id") or None,
                "batch": row.get("batch") or None,
                "plex_channel": row.get("plex_channel") or None,
            }
        )
    if len(samples) < 2:
        raise ValueError("Proteomics analysis requires at least 2 samples in sample_manifest_file")
    return samples


def _select_id_column(headers: list[str]) -> str:
    for candidate in ("protein_id", "uniprot_id", "protein_group", "feature_id"):
        if candidate in headers:
            return candidate
    raise ValueError(
        "quant_matrix_file must include a feature identifier column "
        "(protein_id, uniprot_id, protein_group, or feature_id)"
    )


def _is_decoy_or_contaminant(protein_id: str, row: dict[str, str]) -> str | None:
    upper_id = protein_id.upper()
    if upper_id.startswith("REV__") or (row.get("reverse") or "").strip() == "+":
        return "reverse"
    if upper_id.startswith("CON__") or (row.get("potential_contaminant") or "").strip() == "+":
        return "contaminant"
    return None


def _diagnose_mar_vs_mnar(
    mean_intensities: list[float],
    detection_rates: list[float],
) -> dict[str, Any]:
    paired = [
        (m, d)
        for m, d in zip(mean_intensities, detection_rates)
        if math.isfinite(m) and math.isfinite(d)
    ]
    partial_only = [(m, d) for m, d in paired if 0.0 < d < 1.0]
    if len(partial_only) < 5:
        return {
            "status": "insufficient_partial_missingness_for_correlation",
            "partially_missing_feature_count": len(partial_only),
            "dominant_pattern": "indeterminate",
        }
    rho = float(spearmanr([x[0] for x in partial_only], [x[1] for x in partial_only]).statistic)
    pval = float(spearmanr([x[0] for x in partial_only], [x[1] for x in partial_only]).pvalue)
    pattern = (
        "intensity_dependent_mnar_signal"
        if math.isfinite(rho) and rho > 0.30 and pval < 0.05
        else "no_strong_intensity_dropout_bias_detected"
    )
    return {
        "status": "computed",
        "partially_missing_feature_count": len(partial_only),
        "spearman_mean_intensity_vs_detection_rate": rho if math.isfinite(rho) else None,
        "pvalue": pval if math.isfinite(pval) else None,
        "dominant_pattern": pattern,
        "interpretation": (
            "Positive correlation between mean protein intensity and detection rate indicates left-censored "
            "MNAR missingness; avoid naive mean imputation or silent zero-filling."
        ),
    }


def execute_proteomics_adapter(
    *,
    metadata: ProteomicsAnalysisMetadata,
    sample_manifest_bytes: bytes,
    quant_matrix_bytes: bytes,
) -> dict[str, Any]:
    """Parse, QC, normalize, and test LC-MS/MS proteomics protein group intensities."""
    spec = MODALITY_BY_ID["proteomics"]
    if metadata.data_level not in spec.valid_data_levels:
        raise ValueError(f"Invalid data_level '{metadata.data_level}' for proteomics. Allowed: {list(spec.valid_data_levels)}")
    if metadata.feature_namespace not in spec.feature_namespaces:
        raise ValueError(
            f"Unsupported feature_namespace '{metadata.feature_namespace}' for proteomics. "
            f"Allowed: {list(spec.feature_namespaces)}"
        )
    missing_refs = [f for f in spec.required_reference_fields if not metadata.reference_metadata.get(f)]
    if missing_refs:
        raise ValueError(f"Missing required reference_metadata fields for proteomics: {', '.join(missing_refs)}")

    samples = _parse_sample_manifest(sample_manifest_bytes)
    sample_ids = [s["sample_id"] for s in samples]
    condition_by_sample = {s["sample_id"]: s["condition"] for s in samples}
    for c in metadata.contrasts:
        if c.numerator_condition not in condition_by_sample.values() or c.denominator_condition not in condition_by_sample.values():
            raise ValueError(f"Contrast '{c.contrast_id}' references a condition missing from sample_manifest_file")

    headers, rows = read_delimited_rows(quant_matrix_bytes, "quant_matrix_file")
    id_col = _select_id_column(headers)
    missing_cols = sorted(set(sample_ids) - set(headers))
    if missing_cols:
        raise ValueError(f"quant_matrix_file is missing sample columns: {', '.join(missing_cols)}")

    feature_ids: list[str] = []
    feature_symbols: list[str | None] = []
    seen_features: set[str] = set()
    raw_by_sample: dict[str, list[float | None]] = {sid: [] for sid in sample_ids}
    reverse_removed = 0
    contaminant_removed = 0
    positive_linear_count = 0
    nonnegative_gt_100_count = 0

    for row in rows:
        pid = row[id_col]
        if not pid:
            raise ValueError(f"Empty identifier in column '{id_col}'")
        flag = _is_decoy_or_contaminant(pid, row)
        if flag == "reverse":
            reverse_removed += 1
            continue
        if flag == "contaminant":
            contaminant_removed += 1
            continue
        if pid in seen_features:
            raise ValueError(f"Duplicate proteomics feature identifier: {pid}")
        seen_features.add(pid)
        symbol = (row.get("gene_symbol") or row.get("gene_name") or "").strip().upper() or None
        feature_ids.append(pid)
        feature_symbols.append(symbol)
        for sid in sample_ids:
            val = parse_optional_float(row.get(sid))
            if metadata.data_level != "log2_normalized_protein" and val is not None and val == 0.0:
                val = None
            raw_by_sample[sid].append(val)
            if val is not None and val > 0:
                positive_linear_count += 1
                if val > 100.0:
                    nonnegative_gt_100_count += 1

    if len(feature_ids) < 2:
        raise ValueError("Proteomics matrix must retain at least 2 valid non-decoy features")

    should_log2 = (
        metadata.log2_transform_policy == "apply_log2"
        or (
            metadata.log2_transform_policy == "auto"
            and metadata.data_level != "log2_normalized_protein"
            and positive_linear_count > 0
            and nonnegative_gt_100_count > 0
        )
    )
    if metadata.log2_transform_policy == "already_log2" and metadata.data_level == "protein_group_lfq" and nonnegative_gt_100_count > len(feature_ids):
        raise ValueError("Intensity scale appears linear (>100) while log2_transform_policy='already_log2'")

    log2_by_sample: dict[str, list[float | None]] = {sid: [] for sid in sample_ids}
    for sid in sample_ids:
        for val in raw_by_sample[sid]:
            if val is None:
                log2_by_sample[sid].append(None)
            elif should_log2:
                if val <= 0.0:
                    raise ValueError(f"Cannot apply log2 transform to non-positive proteomics intensity in {sid}: {val}")
                log2_by_sample[sid].append(math.log2(val))
            else:
                log2_by_sample[sid].append(val)

    # Sample-level medians on observed log2 intensities
    sample_medians: dict[str, float] = {}
    all_obs: list[float] = []
    for sid in sample_ids:
        obs = [v for v in log2_by_sample[sid] if v is not None]
        if obs:
            sample_medians[sid] = float(np.median(obs))
            all_obs.extend(obs)
        else:
            sample_medians[sid] = 0.0
    global_median = float(np.median(all_obs)) if all_obs else 0.0

    norm_by_sample: dict[str, list[float | None]] = {}
    for sid in sample_ids:
        shift = (global_median - sample_medians[sid]) if metadata.normalization_method == "median_centering" else 0.0
        norm_by_sample[sid] = [None if v is None else (v + shift) for v in log2_by_sample[sid]]

    # Sample & condition QC
    sample_qc: list[dict[str, Any]] = []
    total_missing = 0
    total_entries = len(feature_ids) * len(sample_ids)
    high_missing_samples: list[str] = []
    for s in samples:
        sid = s["sample_id"]
        vals = norm_by_sample[sid]
        obs = [v for v in vals if v is not None]
        miss_count = len(vals) - len(obs)
        total_missing += miss_count
        miss_frac = miss_count / len(vals)
        if miss_frac > metadata.missing_fraction_block_threshold:
            high_missing_samples.append(sid)
        sample_qc.append(
            {
                "sample_id": sid,
                "condition": s["condition"],
                "biological_replicate_id": s["biological_replicate_id"],
                "batch": s.get("batch"),
                "quantified_feature_count": len(obs),
                "missing_feature_count": miss_count,
                "missing_fraction": miss_frac,
                "raw_log2_median": sample_medians[sid] if obs else None,
                "normalized_log2_median": float(np.median(obs)) if obs else None,
                "normalized_log2_iqr": float(np.percentile(obs, 75) - np.percentile(obs, 25)) if obs else None,
            }
        )

    feat_means: list[float] = []
    feat_det_rates: list[float] = []
    for idx in range(len(feature_ids)):
        obs = [norm_by_sample[sid][idx] for sid in sample_ids if norm_by_sample[sid][idx] is not None]
        det_rate = len(obs) / len(sample_ids)
        if obs:
            feat_means.append(float(np.mean(obs)))
            feat_det_rates.append(det_rate)

    mar_mnar = _diagnose_mar_vs_mnar(feat_means, feat_det_rates)
    batch_audit = check_batch_confounding(samples)
    rep_corr = compute_replicate_correlations(sample_ids, norm_by_sample)
    pca_2d = compute_pca_2d(sample_ids, norm_by_sample)

    cond_reps: dict[str, set[str]] = defaultdict(set)
    for s in samples:
        cond_reps[s["condition"]].add(s["biological_replicate_id"])
    under_replicated = sorted(c for c, reps in cond_reps.items() if len(reps) < metadata.min_valid_replicates_per_group)

    warnings: list[str] = []
    if batch_audit["confounded"]:
        warnings.append("Condition and batch appear completely confounded across proteomics runs.")
    if under_replicated:
        warnings.append(f"Conditions with fewer than {metadata.min_valid_replicates_per_group} biological replicates: {', '.join(under_replicated)}")
    if high_missing_samples:
        warnings.append(f"Samples exceeding missing_fraction threshold ({metadata.missing_fraction_block_threshold}): {', '.join(high_missing_samples)}")

    overall_missing_fraction = total_missing / total_entries
    qc_status = (
        "blocked_excessive_missingness"
        if len(high_missing_samples) == len(samples) or overall_missing_fraction > 0.75
        else ("review_required" if warnings else "qc_passed")
    )

    contrast_specs = [c.model_dump() for c in metadata.contrasts]
    contrast_results = run_welch_contrasts(
        feature_ids=feature_ids,
        feature_symbols=feature_symbols,
        log_values_by_sample=norm_by_sample,
        condition_by_sample=condition_by_sample,
        contrasts=contrast_specs,
        fdr_threshold=metadata.fdr_threshold,
        min_replicates_per_group=metadata.min_valid_replicates_per_group,
    )

    mqc_hits_by_contrast: dict[str, list[dict[str, Any]]] = {}
    for cid, cbody in contrast_results.items():
        if cbody.get("status") != "completed":
            continue
        # Scan normalized matrix mean differences for declared MQC symbols regardless of top-25 rank
        num_samples = [sid for sid, cond in condition_by_sample.items() if cond == cbody["numerator_condition"]]
        den_samples = [sid for sid, cond in condition_by_sample.items() if cond == cbody["denominator_condition"]]
        hits: list[dict[str, Any]] = []
        for idx, sym in enumerate(feature_symbols):
            if sym and sym in MQC_PROTEOSTASIS_SYMBOLS:
                vals_n = [norm_by_sample[s][idx] for s in num_samples if norm_by_sample[s][idx] is not None]
                vals_d = [norm_by_sample[s][idx] for s in den_samples if norm_by_sample[s][idx] is not None]
                if vals_n and vals_d:
                    hits.append(
                        {
                            "feature_id": feature_ids[idx],
                            "gene_symbol": sym,
                            "log2_fold_change": float(np.mean(vals_n) - np.mean(vals_d)),
                            "n_numerator": len(vals_n),
                            "n_denominator": len(vals_d),
                        }
                    )
        mqc_hits_by_contrast[cid] = hits

    return {
        "modality": "proteomics",
        "epistemological_status": "estimated",
        "qc_report": {
            "status": qc_status,
            "data_level": metadata.data_level,
            "log2_transformed_by_adapter": should_log2,
            "normalization_method": metadata.normalization_method,
            "raw_rows_read": len(rows),
            "reverse_decoys_removed": reverse_removed,
            "contaminants_removed": contaminant_removed,
            "retained_feature_count": len(feature_ids),
            "overall_missing_fraction": overall_missing_fraction,
            "mar_vs_mnar_diagnostic": mar_mnar,
            "replicate_correlations": rep_corr,
            "pca_2d": pca_2d,
            "batch_audit": batch_audit,
            "warnings": warnings,
            "samples": sample_qc,
        },
        "result_report": {
            "contrasts": contrast_results,
            "mqc_proteostasis_descriptive_markers": mqc_hits_by_contrast,
            "prohibited_inferences": list(spec.prohibited_inferences),
            "calibration_gate": {
                "status": "blocked",
                "eligible_for_parameter_calibration": False,
                "reason": "Proteomics group abundance alone does not prove enzyme flux, proteolytic cleavage rate, or clinical validity without targeted functional validation.",
            },
            "clinical_use_authorized": False,
        },
        "sample_manifest": samples,
    }

