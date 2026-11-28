"""Quantitative Metabolomics adapter with Pooled QC RSD drift & blank contamination audit (Etapa 7 / Marco 3)."""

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
    parse_optional_float,
    read_delimited_rows,
    run_welch_contrasts,
)
from medusa.bioinformatics.catalog import MODALITY_BY_ID
from medusa.bioinformatics.contracts import MetabolomicsAnalysisMetadata

VALID_SAMPLE_ROLES: frozenset[str] = frozenset({"biological", "pooled_qc", "extraction_blank"})

REDOX_ENERGY_PAIRS: tuple[tuple[str, set[str], set[str]], ...] = (
    ("NAD_to_NADH", {"NAD+", "NAD", "HMDB0000902"}, {"NADH", "HMDB0001487"}),
    ("GSH_to_GSSG", {"GSH", "GLUTATHIONE", "HMDB0000125"}, {"GSSG", "OXIDIZED_GLUTATHIONE", "HMDB0003337"}),
    ("ATP_to_ADP", {"ATP", "HMDB0000538"}, {"ADP", "HMDB0001341"}),
)


def _parse_sample_manifest(data: bytes) -> list[dict[str, Any]]:
    headers, rows = read_delimited_rows(data, "sample_manifest_file")
    required = {"sample_id", "condition", "biological_replicate_id"}
    missing = sorted(required - set(headers))
    if missing:
        raise ValueError(f"sample_manifest_file missing required columns: {', '.join(missing)}")
    samples: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        sid = row["sample_id"]
        role = (row.get("sample_role") or "biological").strip().lower()
        if role not in VALID_SAMPLE_ROLES:
            raise ValueError(f"Unsupported sample_role '{role}' for sample {sid}. Allowed: {sorted(VALID_SAMPLE_ROLES)}")
        if not sid or not row["condition"] or not row["biological_replicate_id"]:
            raise ValueError("sample_id, condition, and biological_replicate_id must be non-empty")
        if sid in seen:
            raise ValueError(f"duplicate sample_id: {sid}")
        seen.add(sid)
        inj_raw = row.get("injection_order")
        inj_order = int(inj_raw) if inj_raw else None
        samples.append(
            {
                "sample_id": sid,
                "sample_role": role,
                "condition": row["condition"],
                "biological_replicate_id": row["biological_replicate_id"],
                "donor_or_subject_id": row.get("donor_or_subject_id") or None,
                "batch": row.get("batch") or None,
                "injection_order": inj_order,
            }
        )
    bio_count = sum(1 for s in samples if s["sample_role"] == "biological")
    if bio_count < 2:
        raise ValueError("Metabolomics analysis requires at least 2 biological samples")
    return samples


def _select_feature_col(headers: list[str]) -> str:
    for candidate in ("feature_id", "hmdb_id", "metabolite_id", "chebi_id"):
        if candidate in headers:
            return candidate
    raise ValueError(
        "quant_matrix_file must include a feature identifier column "
        "(feature_id, hmdb_id, metabolite_id, or chebi_id)"
    )


def execute_metabolomics_adapter(
    *,
    metadata: MetabolomicsAnalysisMetadata,
    sample_manifest_bytes: bytes,
    quant_matrix_bytes: bytes,
) -> dict[str, Any]:
    """Audit Pooled QC RSD drift, blank contamination, normalize metabolite intensities, and test contrasts."""
    spec = MODALITY_BY_ID["metabolomics"]
    if metadata.data_level not in spec.valid_data_levels:
        raise ValueError(f"Invalid data_level '{metadata.data_level}' for metabolomics. Allowed: {list(spec.valid_data_levels)}")
    if metadata.feature_namespace not in spec.feature_namespaces:
        raise ValueError(
            f"Unsupported feature_namespace '{metadata.feature_namespace}' for metabolomics. "
            f"Allowed: {list(spec.feature_namespaces)}"
        )
    missing_refs = [f for f in spec.required_reference_fields if not metadata.reference_metadata.get(f)]
    if missing_refs:
        raise ValueError(f"Missing required reference_metadata fields for metabolomics: {', '.join(missing_refs)}")

    samples = _parse_sample_manifest(sample_manifest_bytes)
    all_sample_ids = [s["sample_id"] for s in samples]
    bio_samples = [s for s in samples if s["sample_role"] == "biological"]
    qc_samples = [s for s in samples if s["sample_role"] == "pooled_qc"]
    blank_samples = [s for s in samples if s["sample_role"] == "extraction_blank"]

    bio_ids = [s["sample_id"] for s in bio_samples]
    qc_ids = [s["sample_id"] for s in qc_samples]
    blank_ids = [s["sample_id"] for s in blank_samples]

    condition_by_bio = {s["sample_id"]: s["condition"] for s in bio_samples}
    for c in metadata.contrasts:
        if c.numerator_condition not in condition_by_bio.values() or c.denominator_condition not in condition_by_bio.values():
            raise ValueError(f"Contrast '{c.contrast_id}' references a condition missing from biological samples")

    headers, rows = read_delimited_rows(quant_matrix_bytes, "quant_matrix_file")
    id_col = _select_feature_col(headers)
    missing_cols = sorted(set(all_sample_ids) - set(headers))
    if missing_cols:
        raise ValueError(f"quant_matrix_file is missing sample columns: {', '.join(missing_cols)}")

    feature_ids: list[str] = []
    feature_names: list[str | None] = []
    raw_by_sample: dict[str, list[float | None]] = {sid: [] for sid in all_sample_ids}
    seen_features: set[str] = set()
    is_row_idx: int | None = None

    for idx, row in enumerate(rows):
        fid = row[id_col]
        if not fid:
            raise ValueError(f"Empty identifier in column '{id_col}'")
        if fid in seen_features:
            raise ValueError(f"Duplicate metabolomics feature_id: {fid}")
        seen_features.add(fid)
        name = (row.get("metabolite_name") or row.get("hmdb_id") or fid).strip()
        is_flag = (row.get("is_internal_standard") or "").strip().lower() in {"1", "true", "yes"}
        if metadata.internal_standard_feature_id and fid == metadata.internal_standard_feature_id:
            is_row_idx = idx
        elif is_row_idx is None and is_flag:
            is_row_idx = idx
        feature_ids.append(fid)
        feature_names.append(name)
        for sid in all_sample_ids:
            val = parse_optional_float(row.get(sid))
            if val is not None and val < 0.0:
                raise ValueError(f"Negative metabolite area/concentration not permitted for {fid}/{sid}: {val}")
            raw_by_sample[sid].append(val)

    if len(feature_ids) < 2:
        raise ValueError("Metabolomics matrix requires at least 2 features")

    # 1 & 2. Pooled QC RSD, injection-order drift & extraction blank carryover audits
    qc_audit, blank_audit, warnings = compute_lcms_pooled_qc_and_blanks(
        feature_ids=feature_ids,
        feature_labels=feature_names,
        raw_by_sample=raw_by_sample,
        bio_ids=bio_ids,
        qc_samples=qc_samples,
        blank_ids=blank_ids,
        qc_rsd_threshold=metadata.qc_rsd_threshold,
        blank_ratio_threshold=metadata.blank_ratio_threshold,
        min_pooled_qc_injections=metadata.min_pooled_qc_injections,
        feature_label_key="metabolite_name",
    )

    # 3. Sample normalization & log2(x + 1) transform
    if metadata.normalization_method == "internal_standard_and_log2":
        if is_row_idx is None:
            raise ValueError("internal_standard_and_log2 requested, but no internal standard row was declared or flagged")
        is_vals = {
            sid: raw_by_sample[sid][is_row_idx]
            for sid in bio_ids
        }
        if any(v is None or v <= 0.0 for v in is_vals.values()):
            raise ValueError("Internal standard row has missing/non-positive value in biological samples")
        ref_is = float(np.median([v for v in is_vals.values() if v is not None]))
        scale_factors = {sid: ref_is / float(is_vals[sid]) for sid in bio_ids}
    elif metadata.normalization_method == "median_and_log2":
        sample_meds = {
            sid: float(np.median([v for v in raw_by_sample[sid] if v is not None and v > 0]))
            for sid in bio_ids
            if any(v is not None and v > 0 for v in raw_by_sample[sid])
        }
        target_med = float(np.median(list(sample_meds.values()))) if sample_meds else 1.0
        scale_factors = {
            sid: (target_med / sample_meds[sid]) if sample_meds.get(sid, 0.0) > 0 else 1.0
            for sid in bio_ids
        }
    else:
        scale_factors = {sid: 1.0 for sid in bio_ids}

    scaled_bio: dict[str, list[float | None]] = {}
    log2_bio: dict[str, list[float | None]] = {}
    for sid in bio_ids:
        fac = scale_factors[sid]
        scaled_col: list[float | None] = []
        log_col: list[float | None] = []
        for val in raw_by_sample[sid]:
            if val is None:
                scaled_col.append(None)
                log_col.append(None)
            else:
                sval = val * fac
                scaled_col.append(sval)
                log_col.append(math.log2(sval + 1.0))
        scaled_bio[sid] = scaled_col
        log2_bio[sid] = log_col

    # 4. Descriptive Redox / Energy pool ratios (no flux claim)
    id_and_name_index: dict[str, int] = {}
    for idx, (fid, name) in enumerate(zip(feature_ids, feature_names)):
        id_and_name_index[fid.upper()] = idx
        if name:
            id_and_name_index[name.upper()] = idx

    redox_ratios: list[dict[str, Any]] = []
    for ratio_name, num_keys, den_keys in REDOX_ENERGY_PAIRS:
        num_idx = next((id_and_name_index[k] for k in num_keys if k in id_and_name_index), None)
        den_idx = next((id_and_name_index[k] for k in den_keys if k in id_and_name_index), None)
        if num_idx is None or den_idx is None:
            continue
        by_cond: dict[str, list[float]] = defaultdict(list)
        for s in bio_samples:
            nv = scaled_bio[s["sample_id"]][num_idx]
            dv = scaled_bio[s["sample_id"]][den_idx]
            if nv is not None and dv is not None and dv > 0.0:
                by_cond[s["condition"]].append(nv / dv)
        if by_cond:
            redox_ratios.append(
                {
                    "ratio_id": ratio_name,
                    "numerator_feature": feature_names[num_idx] or feature_ids[num_idx],
                    "denominator_feature": feature_names[den_idx] or feature_ids[den_idx],
                    "mean_ratio_by_condition": {c: float(np.mean(vals)) for c, vals in sorted(by_cond.items())},
                    "epistemological_note": "Descriptive steady-state ratio only; does not measure synthesis vs consumption flux.",
                }
            )

    batch_audit = check_batch_confounding(bio_samples)
    if batch_audit["confounded"]:
        warnings.append("Condition and batch appear completely confounded across biological metabolomics samples.")

    contrasts = run_welch_contrasts(
        feature_ids=feature_ids,
        feature_symbols=feature_names,
        log_values_by_sample=log2_bio,
        condition_by_sample=condition_by_bio,
        contrasts=[c.model_dump() for c in metadata.contrasts],
        fdr_threshold=metadata.fdr_threshold,
        min_replicates_per_group=2,
    )

    return {
        "modality": "metabolomics",
        "epistemological_status": "estimated",
        "qc_report": {
            "status": "review_required" if warnings else "qc_passed",
            "data_level": metadata.data_level,
            "normalization_method": metadata.normalization_method,
            "total_samples": len(samples),
            "biological_sample_count": len(bio_ids),
            "pooled_qc_count": len(qc_ids),
            "extraction_blank_count": len(blank_ids),
            "feature_count": len(feature_ids),
            "pooled_qc_rsd_audit": qc_audit,
            "blank_contamination_audit": blank_audit,
            "replicate_correlations": compute_replicate_correlations(bio_ids, log2_bio),
            "pca_2d": compute_pca_2d(bio_ids, log2_bio),
            "batch_audit": batch_audit,
            "warnings": warnings,
        },
        "result_report": {
            "contrasts": contrasts,
            "descriptive_redox_and_energy_pools": redox_ratios,
            "prohibited_inferences": list(spec.prohibited_inferences),
            "calibration_gate": {
                "status": "blocked",
                "eligible_for_parameter_calibration": False,
                "reason": "Steady-state metabolite pool levels do not measure flux or calibrate MQC/ISR rates.",
            },
            "clinical_use_authorized": False,
        },
        "sample_manifest": samples,
    }
