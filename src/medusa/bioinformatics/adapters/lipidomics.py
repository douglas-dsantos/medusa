"""Lipidomics (LC-MS lipid species peaks, class-IS normalization & unsaturation summary) adapter."""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

import numpy as np

from medusa.bioinformatics.adapters.common import (
    check_batch_confounding,
    compute_lcms_pooled_qc_and_blanks,
    compute_pca_2d,
    compute_replicate_correlations,
    parse_manifest_csv,
    parse_optional_float,
    read_delimited_rows,
    run_welch_contrasts,
    validate_contrast_conditions,
    validate_modality_adapter_metadata,
)
from medusa.bioinformatics.contracts import LipidomicsAnalysisMetadata

_TABULAR_LEVELS = ("species_peak_areas", "class_internal_std_normalized", "molar_species_concentration")


def _parse_lipidomics_samples(data: bytes) -> list[dict[str, Any]]:
    _, rows = parse_manifest_csv(
        data,
        label="sample_manifest_file",
        required_cols=("sample_id", "condition"),
        id_col="sample_id",
        min_rows=2,
    )
    samples: list[dict[str, Any]] = []
    for row in rows:
        role = (row.get("sample_role") or "biological").strip().lower()
        if role not in {"biological", "pooled_qc", "extraction_blank"}:
            raise ValueError(f"Unsupported sample_role in lipidomics manifest: {role}")
        inj = parse_optional_float(row.get("injection_order"))
        samples.append(
            {
                "sample_id": row["sample_id"].strip(),
                "condition": row["condition"].strip(),
                "sample_role": role,
                "biological_replicate_id": (row.get("biological_replicate_id") or row["sample_id"]).strip(),
                "donor_or_subject_id": (row.get("donor_or_subject_id") or "").strip() or None,
                "batch": (row.get("batch") or "").strip() or None,
                "injection_order": int(inj) if inj is not None else None,
            }
        )
    if sum(1 for s in samples if s["sample_role"] == "biological") < 2:
        raise ValueError("Lipidomics analysis requires at least 2 biological samples")
    return samples


def _select_lipid_id_col(headers: list[str]) -> str:
    for cand in ("lipid_id", "species_id", "feature_id"):
        if cand in headers:
            return cand
    raise ValueError("quant_matrix_file must include a lipid_id, species_id, or feature_id column")


def execute_lipidomics_adapter(
    *,
    metadata: LipidomicsAnalysisMetadata,
    sample_manifest_bytes: bytes,
    quant_matrix_bytes: bytes,
) -> dict[str, Any]:
    """Parse, QC, normalize, and summarize LC-MS lipid species and class remodeling."""
    spec = validate_modality_adapter_metadata("lipidomics", metadata, tabular_data_levels=_TABULAR_LEVELS)
    samples = _parse_lipidomics_samples(sample_manifest_bytes)
    all_sample_ids = [s["sample_id"] for s in samples]
    bio_samples = [s for s in samples if s["sample_role"] == "biological"]
    qc_samples = [s for s in samples if s["sample_role"] == "pooled_qc"]
    blank_ids = [s["sample_id"] for s in samples if s["sample_role"] == "extraction_blank"]
    bio_ids = [s["sample_id"] for s in bio_samples]
    condition_by_bio = {s["sample_id"]: s["condition"] for s in bio_samples}
    validate_contrast_conditions(metadata.contrasts, set(condition_by_bio.values()), "sample_manifest_file")

    headers, rows = read_delimited_rows(quant_matrix_bytes, "quant_matrix_file")
    missing_cols = [sid for sid in all_sample_ids if sid not in headers]
    if missing_cols:
        raise ValueError(f"quant_matrix_file missing columns for samples: {', '.join(missing_cols)}")
    id_col = _select_lipid_id_col(headers)

    lipid_ids: list[str] = []
    lipid_names: list[str] = []
    lipid_classes: list[str | None] = []
    seen_ids: set[str] = set()
    raw_by_sample: dict[str, list[float | None]] = {sid: [] for sid in all_sample_ids}
    is_rows_by_class: dict[str, int] = {}
    fallback_is_idx: int | None = None
    recoveries: list[float] = []
    adduct_missing_count = 0
    class_missing_count = 0
    isobaric_signatures: dict[tuple[str, str, str, str], list[str]] = defaultdict(list)

    for idx, row in enumerate(rows):
        lid = row[id_col].strip()
        if not lid:
            raise ValueError(f"Empty identifier in column '{id_col}'")
        if lid in seen_ids:
            raise ValueError(f"Duplicate lipid identifier in quant_matrix_file: {lid}")
        seen_ids.add(lid)
        lclass = (row.get("lipid_class") or "").strip().upper() or None
        adduct = (row.get("adduct") or "").strip() or None
        carbons = (row.get("total_carbons") or "").strip()
        dbonds = (row.get("double_bonds") or "").strip()
        if lclass is None:
            class_missing_count += 1
        if adduct is None:
            adduct_missing_count += 1
        if lclass and carbons and dbonds:
            isobaric_signatures[(lclass, carbons, dbonds, adduct or "unspecified")].append(lid)
        rec = parse_optional_float(row.get("spike_recovery_pct"))
        if rec is not None:
            recoveries.append(rec)
        if (row.get("is_internal_standard") or "").strip().lower() in {"1", "true", "yes", "y"}:
            if fallback_is_idx is None:
                fallback_is_idx = idx
            if lclass and lclass not in is_rows_by_class:
                is_rows_by_class[lclass] = idx
        lipid_ids.append(lid)
        lipid_names.append((row.get("species_name") or lid).strip())
        lipid_classes.append(lclass)
        for sid in all_sample_ids:
            val = parse_optional_float(row.get(sid))
            if val is not None and val < 0.0:
                raise ValueError(f"Negative lipid abundance/concentration not permitted for {lid}/{sid}: {val}")
            raw_by_sample[sid].append(val)

    if len(lipid_ids) < 2:
        raise ValueError("Lipidomics matrix requires at least 2 lipid species")

    qc_audit, blank_audit, warnings = compute_lcms_pooled_qc_and_blanks(
        feature_ids=lipid_ids,
        feature_labels=lipid_names,
        raw_by_sample=raw_by_sample,
        bio_ids=bio_ids,
        qc_samples=qc_samples,
        blank_ids=blank_ids,
        qc_rsd_threshold=metadata.qc_rsd_threshold,
        blank_ratio_threshold=metadata.blank_ratio_threshold,
        min_pooled_qc_injections=metadata.min_pooled_qc_injections,
        feature_label_key="species_name",
    )

    isobaric_overlaps = {
        ":".join(k): v for k, v in isobaric_signatures.items() if len(v) > 1
    }
    if isobaric_overlaps:
        warnings.append(f"{len(isobaric_overlaps)} unresolved isobaric lipid signature group(s) detected.")
    out_of_range_rec = [
        r for r in recoveries if r < metadata.min_recovery_pct or r > metadata.max_recovery_pct
    ]
    if out_of_range_rec:
        warnings.append(
            f"{len(out_of_range_rec)} spike_recovery_pct value(s) fell outside "
            f"[{metadata.min_recovery_pct:.1f}%, {metadata.max_recovery_pct:.1f}%]."
        )

    # Sample/class scaling + log2(x + 1)
    if metadata.normalization_method == "class_internal_std_and_log2":
        if fallback_is_idx is None and not is_rows_by_class:
            raise ValueError("class_internal_std_and_log2 requested, but no is_internal_standard rows declared")
        log2_bio: dict[str, list[float | None]] = {sid: [] for sid in bio_ids}
        ref_medians: dict[int, float] = {}
        for row_idx in set(is_rows_by_class.values()) | ({fallback_is_idx} if fallback_is_idx is not None else set()):
            vals = [raw_by_sample[sid][row_idx] for sid in bio_ids]
            if any(v is None or v <= 0.0 for v in vals):
                raise ValueError("Internal standard species has missing/non-positive intensity in biological samples")
            ref_medians[row_idx] = float(np.median([v for v in vals if v is not None]))
        for idx in range(len(lipid_ids)):
            lclass = lipid_classes[idx]
            is_idx = is_rows_by_class.get(lclass or "", fallback_is_idx)
            assert is_idx is not None
            ref_val = ref_medians[is_idx]
            for sid in bio_ids:
                val = raw_by_sample[sid][idx]
                is_val = raw_by_sample[sid][is_idx]
                assert is_val is not None and is_val > 0.0
                log2_bio[sid].append(None if val is None else math.log2(val * (ref_val / is_val) + 1.0))
    elif metadata.normalization_method == "median_and_log2":
        sample_meds = {
            sid: float(np.median([v for v in raw_by_sample[sid] if v is not None and v > 0]))
            for sid in bio_ids
            if any(v is not None and v > 0 for v in raw_by_sample[sid])
        }
        target_med = float(np.median(list(sample_meds.values()))) if sample_meds else 1.0
        log2_bio = {}
        for sid in bio_ids:
            scale = (target_med / sample_meds[sid]) if (sid in sample_meds and sample_meds[sid] > 0) else 1.0
            log2_bio[sid] = [None if v is None else math.log2(v * scale + 1.0) for v in raw_by_sample[sid]]
    else:
        log2_bio = {
            sid: [None if v is None else math.log2(v + 1.0) for v in raw_by_sample[sid]]
            for sid in bio_ids
        }

    batch_audit = check_batch_confounding(bio_samples)
    if batch_audit["confounded"]:
        warnings.append("Condition and batch appear completely confounded across biological lipidomics samples.")

    class_totals_by_cond: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for s in bio_samples:
        sid = s["sample_id"]
        cond = s["condition"]
        per_class_sum: dict[str, float] = defaultdict(float)
        for idx, val in enumerate(raw_by_sample[sid]):
            if val is not None and lipid_classes[idx]:
                per_class_sum[lipid_classes[idx]] += val
        for lclass, total in per_class_sum.items():
            class_totals_by_cond[cond][lclass].append(total)
    class_summary = {
        cond: {lclass: float(np.mean(vals)) for lclass, vals in sorted(cls_map.items())}
        for cond, cls_map in sorted(class_totals_by_cond.items())
    }

    contrasts = run_welch_contrasts(
        feature_ids=lipid_ids,
        feature_symbols=lipid_names,
        log_values_by_sample=log2_bio,
        condition_by_sample=condition_by_bio,
        contrasts=[c.model_dump() for c in metadata.contrasts],
        fdr_threshold=metadata.fdr_threshold,
        min_replicates_per_group=2,
    )

    return {
        "modality": "lipidomics",
        "epistemological_status": "estimated",
        "qc_report": {
            "status": "review_required" if warnings else "qc_passed",
            "data_level": metadata.data_level,
            "normalization_method": metadata.normalization_method,
            "total_samples": len(samples),
            "biological_sample_count": len(bio_ids),
            "pooled_qc_count": len(qc_samples),
            "extraction_blank_count": len(blank_ids),
            "species_count": len(lipid_ids),
            "pooled_qc_rsd_audit": qc_audit,
            "blank_contamination_audit": blank_audit,
            "adduct_and_class_audit": {
                "species_missing_lipid_class": class_missing_count,
                "species_missing_adduct": adduct_missing_count,
                "unresolved_isobaric_group_count": len(isobaric_overlaps),
                "unresolved_isobaric_groups": dict(list(isobaric_overlaps.items())[:25]),
            },
            "spike_recovery_audit": {
                "evaluated_count": len(recoveries),
                "out_of_range_count": len(out_of_range_rec),
                "min_recovery_pct": min(recoveries) if recoveries else None,
                "max_recovery_pct": max(recoveries) if recoveries else None,
            },
            "replicate_correlations": compute_replicate_correlations(bio_ids, log2_bio),
            "pca_2d": compute_pca_2d(bio_ids, log2_bio),
            "batch_audit": batch_audit,
            "warnings": warnings,
        },
        "result_report": {
            "contrasts": contrasts,
            "descriptive_class_mean_abundance_by_condition": class_summary,
            "membrane_permeability_inference_blocked": True,
            "prohibited_inferences": list(spec.prohibited_inferences),
            "calibration_gate": {
                "status": "blocked",
                "eligible_for_parameter_calibration": False,
                "reason": "Bulk lipid species/class shifts do not measure organelle membrane permeability or MQC rates.",
            },
            "clinical_use_authorized": False,
        },
        "sample_manifest": samples,
    }

