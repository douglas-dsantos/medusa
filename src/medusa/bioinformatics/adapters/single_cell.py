"""Single-cell RNA-seq QC and Donor-level Pseudobulk aggregation adapter (Etapa 7 / Marco 3)."""

from __future__ import annotations

import csv
import io
import math
from collections import Counter, defaultdict
from typing import Any

import numpy as np

from medusa.bioinformatics.adapters.common import (
    check_batch_confounding,
    parse_optional_float,
    read_delimited_rows,
    run_welch_contrasts,
)
from medusa.bioinformatics.catalog import MODALITY_BY_ID
from medusa.bioinformatics.contracts import SingleCellPseudobulkMetadata


def _parse_cell_manifest(data: bytes) -> list[dict[str, Any]]:
    headers, rows = read_delimited_rows(data, "cell_manifest_file")
    required = {"cell_id", "donor_or_subject_id", "condition", "cell_type"}
    missing = sorted(required - set(headers))
    if missing:
        raise ValueError(
            "cell_manifest_file missing required columns (mandatory anti-pseudoreplication contract): "
            + ", ".join(missing)
        )
    cells: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        cid = row["cell_id"]
        donor = row["donor_or_subject_id"]
        cond = row["condition"]
        ctype = row["cell_type"]
        if not cid or not donor or not cond or not ctype:
            raise ValueError("cell_id, donor_or_subject_id, condition, and cell_type cannot be empty")
        if cid in seen:
            raise ValueError(f"Duplicate cell_id in cell_manifest_file: {cid}")
        seen.add(cid)
        n_counts_raw = parse_optional_float(row.get("n_counts"))
        n_genes_raw = parse_optional_float(row.get("n_genes"))
        pct_mt_raw = parse_optional_float(row.get("pct_counts_mt"))
        is_doublet = (row.get("is_doublet") or "").strip().lower() in {"1", "true", "yes"}
        cells.append(
            {
                "cell_id": cid,
                "donor_or_subject_id": donor,
                "condition": cond,
                "cell_type": ctype,
                "batch": row.get("batch") or None,
                "declared_n_counts": int(round(n_counts_raw)) if n_counts_raw is not None else None,
                "declared_n_genes": int(round(n_genes_raw)) if n_genes_raw is not None else None,
                "declared_pct_counts_mt": pct_mt_raw,
                "is_doublet": is_doublet,
            }
        )
    if len(cells) < 2:
        raise ValueError("Single-cell pseudobulk adapter requires at least 2 cells")
    return cells


def _build_pseudobulk_csv(
    gene_ids: list[str],
    gene_symbols: list[str | None],
    donor_ct_keys: list[tuple[str, str, str]],
    pseudobulk_counts: dict[tuple[str, str, str], np.ndarray],
) -> bytes:
    stream = io.StringIO()
    writer = csv.writer(stream)
    col_names = [f"{donor}::{cond}::{ctype}" for donor, cond, ctype in donor_ct_keys]
    writer.writerow(["gene_id", "gene_symbol", *col_names])
    for g_idx, gid in enumerate(gene_ids):
        row = [gid, gene_symbols[g_idx] or ""]
        for key in donor_ct_keys:
            row.append(int(pseudobulk_counts[key][g_idx]))
        writer.writerow(row)
    return stream.getvalue().encode("utf-8")


def execute_single_cell_pseudobulk_adapter(
    *,
    metadata: SingleCellPseudobulkMetadata,
    cell_manifest_bytes: bytes,
    counts_matrix_bytes: bytes,
) -> dict[str, Any]:
    """Run cell-level QC filtering, strictly aggregate raw UMIs per donor x cell_type, and run donor-level tests."""
    spec = MODALITY_BY_ID["single_cell"]
    if metadata.data_level not in spec.valid_data_levels:
        raise ValueError(f"Invalid data_level '{metadata.data_level}' for single_cell. Allowed: {list(spec.valid_data_levels)}")
    if metadata.data_level == "log_normalized_cells":
        raise ValueError("Pseudobulk raw UMI summation requires integer UMI counts, never log_normalized_cells")
    if metadata.feature_namespace not in spec.feature_namespaces:
        raise ValueError(
            f"Unsupported feature_namespace '{metadata.feature_namespace}' for single_cell. "
            f"Allowed: {list(spec.feature_namespaces)}"
        )
    missing_refs = [f for f in spec.required_reference_fields if not metadata.reference_metadata.get(f)]
    if missing_refs:
        raise ValueError(f"Missing required reference_metadata fields for single_cell: {', '.join(missing_refs)}")

    cells = _parse_cell_manifest(cell_manifest_bytes)
    cell_ids = [c["cell_id"] for c in cells]
    headers, rows = read_delimited_rows(counts_matrix_bytes, "counts_matrix_file")
    if "gene_id" not in headers:
        raise ValueError("counts_matrix_file missing required column: gene_id")
    missing_cells = sorted(set(cell_ids) - set(headers))
    if missing_cells:
        raise ValueError(f"counts_matrix_file is missing cell columns: {', '.join(missing_cells[:10])}")

    gene_ids: list[str] = []
    gene_symbols: list[str | None] = []
    is_mt_gene: list[bool] = []
    seen_genes: set[str] = set()
    counts_by_cell: dict[str, list[int]] = {cid: [] for cid in cell_ids}

    for row in rows:
        gid = row["gene_id"]
        if not gid:
            raise ValueError("gene_id cannot be empty in counts_matrix_file")
        if gid in seen_genes:
            raise ValueError(f"Duplicate gene_id in counts_matrix_file: {gid}")
        seen_genes.add(gid)
        sym = (row.get("gene_symbol") or "").strip().upper() or None
        gene_ids.append(gid)
        gene_symbols.append(sym)
        is_mt_gene.append(bool((sym and sym.startswith("MT-")) or gid.upper().startswith("MT-")))
        for cid in cell_ids:
            val = parse_optional_float(row.get(cid))
            if val is None:
                raise ValueError(f"Missing UMI count encountered for {gid}/{cid}; sparse UMI inputs must encode zeros explicitly")
            if val < 0.0 or abs(val - round(val)) > 1e-6:
                raise ValueError(f"Single-cell pseudobulk requires non-negative integer UMI counts ({gid}/{cid}={val})")
            counts_by_cell[cid].append(int(round(val)))

    if len(gene_ids) < 2:
        raise ValueError("counts_matrix_file requires at least 2 genes")

    mt_mask = np.asarray(is_mt_gene, dtype=bool)
    retained_cells: list[dict[str, Any]] = []
    filter_reasons: Counter[str] = Counter()

    for c in cells:
        vec = np.asarray(counts_by_cell[c["cell_id"]], dtype=np.int64)
        total_umi = int(vec.sum())
        detected_genes = int(np.count_nonzero(vec > 0))
        computed_pct_mt = (float(vec[mt_mask].sum()) / total_umi * 100.0) if (mt_mask.any() and total_umi > 0) else 0.0
        n_counts = c["declared_n_counts"] if c["declared_n_counts"] is not None else total_umi
        n_genes = c["declared_n_genes"] if c["declared_n_genes"] is not None else detected_genes
        pct_mt = c["declared_pct_counts_mt"] if c["declared_pct_counts_mt"] is not None else computed_pct_mt

        failed: list[str] = []
        if c["is_doublet"]:
            failed.append("doublet")
        if n_counts < metadata.min_umi_per_cell:
            failed.append("low_umi")
        if n_genes < metadata.min_genes_per_cell:
            failed.append("low_genes")
        if pct_mt > metadata.max_pct_mt:
            failed.append("high_mito_pct")

        if failed:
            for r in failed:
                filter_reasons[r] += 1
        else:
            retained_cells.append({**c, "umi_count": n_counts, "detected_genes": n_genes, "pct_counts_mt": pct_mt})

    if not retained_cells:
        raise ValueError("All cells failed single-cell QC thresholds; cannot construct donor pseudobulk profiles")

    # Aggregate raw integer counts per (donor_or_subject_id, condition, cell_type)
    group_cells: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for c in retained_cells:
        group_cells[(c["donor_or_subject_id"], c["condition"], c["cell_type"])].append(c)

    donor_ct_counts: dict[tuple[str, str, str], np.ndarray] = {}
    excluded_low_cell_groups: list[dict[str, Any]] = []
    eligible_groups: list[tuple[str, str, str]] = []
    for key in sorted(group_cells):
        donor, cond, ctype = key
        c_list = group_cells[key]
        if len(c_list) < metadata.min_cells_per_donor_celltype:
            excluded_low_cell_groups.append(
                {
                    "donor_or_subject_id": donor,
                    "condition": cond,
                    "cell_type": ctype,
                    "cell_count": len(c_list),
                    "reason": f"fewer than min_cells_per_donor_celltype={metadata.min_cells_per_donor_celltype}",
                }
            )
            continue
        acc = np.zeros(len(gene_ids), dtype=np.int64)
        for c in c_list:
            acc += np.asarray(counts_by_cell[c["cell_id"]], dtype=np.int64)
        donor_ct_counts[key] = acc
        eligible_groups.append(key)

    pseudobulk_csv_bytes = _build_pseudobulk_csv(gene_ids, gene_symbols, eligible_groups, donor_ct_counts) if eligible_groups else b""

    # Donor-level summaries per cell_type (NO cell-level p-values!)
    all_cell_types = metadata.target_cell_types or sorted({c["cell_type"] for c in retained_cells})
    pseudobulk_results: dict[str, Any] = {}
    donor_manifest_summary: list[dict[str, Any]] = []
    seen_donor_samples: set[tuple[str, str]] = set()
    for donor, cond, ctype in eligible_groups:
        if (donor, cond) not in seen_donor_samples:
            seen_donor_samples.add((donor, cond))
            batch_vals = sorted({c["batch"] for c in retained_cells if c["donor_or_subject_id"] == donor and c["condition"] == cond and c.get("batch")})
            donor_manifest_summary.append(
                {
                    "sample_id": f"{donor}::{cond}",
                    "condition": cond,
                    "biological_replicate_id": donor,
                    "donor_or_subject_id": donor,
                    "batch": batch_vals[0] if len(batch_vals) == 1 else None,
                }
            )

    for ctype in all_cell_types:
        ctype_keys = [k for k in eligible_groups if k[2] == ctype]
        donors_by_cond: dict[str, set[str]] = defaultdict(set)
        log2_cpm_by_donor_key: dict[str, list[float | None]] = {}
        cond_by_donor_key: dict[str, str] = {}
        for key in ctype_keys:
            donor, cond, _ = key
            donors_by_cond[cond].add(donor)
            col_id = f"{donor}::{cond}"
            cond_by_donor_key[col_id] = cond
            vec = donor_ct_counts[key].astype(float)
            lib = float(vec.sum())
            log2_cpm_by_donor_key[col_id] = [math.log2((x / lib * 1e6) + 1.0) if lib > 0 else 0.0 for x in vec]

        contrast_tests = run_welch_contrasts(
            feature_ids=gene_ids,
            feature_symbols=gene_symbols,
            log_values_by_sample=log2_cpm_by_donor_key,
            condition_by_sample=cond_by_donor_key,
            contrasts=[c.model_dump() for c in metadata.contrasts],
            fdr_threshold=metadata.fdr_threshold,
            min_replicates_per_group=metadata.min_donors_per_condition,
        )
        pseudobulk_results[ctype] = {
            "cell_type": ctype,
            "statistical_unit": "donor_or_subject_id",
            "pseudoreplication_prevented": True,
            "donors_per_condition": {c: len(ds) for c, ds in sorted(donors_by_cond.items())},
            "contrasts": contrast_tests,
        }

    batch_audit = check_batch_confounding(donor_manifest_summary)
    warnings: list[str] = []
    if excluded_low_cell_groups:
        warnings.append(f"{len(excluded_low_cell_groups)} donor-cell_type group(s) excluded for < {metadata.min_cells_per_donor_celltype} retained cells.")
    if batch_audit["confounded"]:
        warnings.append("Donor condition and batch appear confounded across single-cell pseudobulk pools.")
    if not eligible_groups:
        warnings.append("No donor-cell_type combination satisfied min_cells_per_donor_celltype.")

    return {
        "modality": "single_cell",
        "epistemological_status": "estimated",
        "derived_pseudobulk_counts_bytes": pseudobulk_csv_bytes or None,
        "qc_report": {
            "status": "blocked_no_eligible_pseudobulk" if not eligible_groups else ("review_required" if warnings else "qc_passed"),
            "data_level": metadata.data_level,
            "raw_cell_count": len(cells),
            "retained_cell_count": len(retained_cells),
            "filtered_cell_count": len(cells) - len(retained_cells),
            "filter_reason_counts": dict(filter_reasons),
            "gene_count": len(gene_ids),
            "eligible_donor_celltype_pools": len(eligible_groups),
            "excluded_low_cell_groups": excluded_low_cell_groups,
            "batch_audit": batch_audit,
            "warnings": warnings,
        },
        "result_report": {
            "statistical_unit": "donor_or_subject_id",
            "pseudoreplication_prevented": True,
            "normalization_for_donor_testing": "log2(CPM+1)_from_summed_raw_UMI_counts",
            "cell_type_results": pseudobulk_results,
            "prohibited_inferences": list(spec.prohibited_inferences),
            "calibration_gate": {
                "status": "blocked",
                "eligible_for_parameter_calibration": False,
                "reason": "Donor-level pseudobulk expression differences do not validate causal intercellular signaling or calibrate tissue models.",
            },
            "clinical_use_authorized": False,
        },
        "sample_manifest": donor_manifest_summary,
    }

