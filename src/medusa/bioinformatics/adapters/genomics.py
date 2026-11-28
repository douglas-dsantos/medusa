"""Genomics (SNV/indel variant table) QC & gene-burden contrast adapter (Etapa 7 / Marco 3)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from scipy.stats import fisher_exact

from medusa.bioinformatics.adapters.common import (
    MQC_STRESS_PATHWAY_GENES,
    benjamini_hochberg,
    check_batch_confounding,
    parse_manifest_csv,
    parse_optional_float,
    read_delimited_rows,
    rows_to_csv_bytes,
    validate_contrast_conditions,
    validate_modality_adapter_metadata,
)
from medusa.bioinformatics.contracts import GenomicsAnalysisMetadata

_TABULAR_LEVELS = ("raw_vcf_calls", "filtered_variant_table")
_TRANSITIONS = frozenset({("A", "G"), ("G", "A"), ("C", "T"), ("T", "C")})
_BASES = frozenset({"A", "C", "G", "T"})


def _parse_genomics_samples(data: bytes) -> list[dict[str, Any]]:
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
                "batch": (row.get("batch") or "").strip() or None,
                "mean_depth": parse_optional_float(row.get("mean_depth")),
                "contamination_estimate": parse_optional_float(row.get("contamination_estimate")),
                "sex_concordance": (row.get("sex_concordance") or "").strip() or None,
            }
        )
    return samples


def _select_col(headers: list[str], candidates: tuple[str, ...], required_label: str) -> str:
    for cand in candidates:
        if cand in headers:
            return cand
    raise ValueError(f"variant_table_file must include a {required_label} column ({', '.join(candidates)})")


def _compute_burden_contrasts(
    *,
    gene_list: list[str],
    gene_carriers: dict[str, set[str]],
    condition_by_sample: dict[str, str],
    contrasts: list[Any],
    fdr_threshold: float,
    min_carriers_per_group: int,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for contrast in contrasts:
        cid = contrast.contrast_id
        num_cond = contrast.numerator_condition
        den_cond = contrast.denominator_condition
        num_samples = [s for s, c in condition_by_sample.items() if c == num_cond]
        den_samples = [s for s, c in condition_by_sample.items() if c == den_cond]
        if len(num_samples) < 2 or len(den_samples) < 2:
            out[cid] = {
                "contrast_id": cid,
                "status": "blocked_insufficient_replicates",
                "numerator_condition": num_cond,
                "denominator_condition": den_cond,
                "numerator_sample_count": len(num_samples),
                "denominator_sample_count": len(den_samples),
                "tested_gene_count": 0,
            }
            continue

        prelim: list[dict[str, Any]] = []
        raw_pvals: list[float] = []
        num_set = set(num_samples)
        den_set = set(den_samples)
        for gene in gene_list:
            carriers = gene_carriers[gene]
            a = len(carriers & num_set)
            b = len(num_set) - a
            c = len(carriers & den_set)
            d = len(den_set) - c
            if max(a, c) < min_carriers_per_group:
                continue
            odds_ratio, pval = fisher_exact([[a, b], [c, d]], alternative="two-sided")
            prop_num = a / len(num_set)
            prop_den = c / len(den_set)
            raw_pvals.append(float(pval))
            prelim.append(
                {
                    "gene_symbol": gene,
                    "numerator_carriers": a,
                    "numerator_total": len(num_set),
                    "denominator_carriers": c,
                    "denominator_total": len(den_set),
                    "burden_rate_difference": prop_num - prop_den,
                    "fisher_odds_ratio": float(odds_ratio) if odds_ratio != float("inf") else None,
                    "pvalue": float(pval),
                    "in_mqc_stress_panel": gene.upper() in MQC_STRESS_PATHWAY_GENES,
                }
            )

        padj_vals = benjamini_hochberg(raw_pvals)
        sig_count = 0
        for row, padj in zip(prelim, padj_vals):
            row["padj"] = padj
            row["significant"] = padj < fdr_threshold
            if row["significant"]:
                sig_count += 1
        ranked = sorted(prelim, key=lambda r: (r["padj"], -abs(r["burden_rate_difference"]), r["gene_symbol"]))
        out[cid] = {
            "contrast_id": cid,
            "status": "completed",
            "method": "two_sided_Fisher_exact_gene_carrier_burden_with_BH_FDR",
            "numerator_condition": num_cond,
            "denominator_condition": den_cond,
            "tested_gene_count": len(prelim),
            "fdr_threshold": fdr_threshold,
            "significant_gene_count": sig_count,
            "top_genes": ranked[:25],
        }
    return out


def execute_genomics_adapter(
    *,
    metadata: GenomicsAnalysisMetadata,
    sample_manifest_bytes: bytes,
    variant_table_bytes: bytes,
) -> dict[str, Any]:
    """Parse, QC, and compute per-sample & gene-burden contrasts from genomic variant tables."""
    spec = validate_modality_adapter_metadata("genomics", metadata, tabular_data_levels=_TABULAR_LEVELS)
    samples = _parse_genomics_samples(sample_manifest_bytes)
    sample_ids = [s["sample_id"] for s in samples]
    sample_id_set = set(sample_ids)
    condition_by_sample = {s["sample_id"]: s["condition"] for s in samples}
    validate_contrast_conditions(metadata.contrasts, set(condition_by_sample.values()), "sample_manifest_file")

    headers, rows = read_delimited_rows(variant_table_bytes, "variant_table_file")
    sample_col = _select_col(headers, ("sample_id",), "sample_id")
    variant_col = _select_col(headers, ("variant_id", "hgvs", "rsid", "locus_id"), "variant_id")
    gene_col = _select_col(headers, ("gene_symbol", "gene_id", "gene"), "gene_symbol")
    ref_col = _select_col(headers, ("ref", "reference_allele"), "ref")
    alt_col = _select_col(headers, ("alt", "alternate_allele"), "alt")

    total_calls = 0
    retained_calls = 0
    filter_reasons: dict[str, int] = defaultdict(int)
    transitions = 0
    transversions = 0
    depths: list[float] = []
    vafs: list[float] = []
    per_sample_pass: dict[str, int] = defaultdict(int)
    gene_carriers: dict[str, set[str]] = defaultdict(set)
    gene_sample_counts: dict[tuple[str, str], int] = defaultdict(int)

    for row in rows:
        sid = row[sample_col].strip()
        if sid not in sample_id_set:
            raise ValueError(f"variant_table_file references sample_id '{sid}' missing from sample_manifest_file")
        total_calls += 1
        vid = row[variant_col].strip()
        gene = row[gene_col].strip()
        ref = row[ref_col].strip().upper()
        alt = row[alt_col].strip().upper()
        if not vid or not gene or not ref or not alt:
            raise ValueError("variant_table_file requires non-empty variant_id, gene, ref, and alt fields")

        filt = (row.get("filter_status") or row.get("filter") or "PASS").strip().upper()
        dp = parse_optional_float(row.get("dp"))
        gq = parse_optional_float(row.get("gq"))
        vaf = parse_optional_float(row.get("vaf"))

        reason: str | None = None
        if filt not in {"PASS", ".", ""}:
            reason = f"filter_{filt.lower()}"
        elif vaf is not None and vaf < metadata.min_vaf:
            reason = "low_vaf"
        elif gq is not None and gq < metadata.min_gq:
            reason = "low_gq"

        if reason is not None:
            filter_reasons[reason] += 1
            continue

        retained_calls += 1
        per_sample_pass[sid] += 1
        gene_carriers[gene].add(sid)
        gene_sample_counts[(gene, sid)] += 1
        if dp is not None:
            depths.append(dp)
        if vaf is not None:
            vafs.append(vaf)
        if len(ref) == 1 and len(alt) == 1 and ref in _BASES and alt in _BASES and ref != alt:
            if (ref, alt) in _TRANSITIONS:
                transitions += 1
            else:
                transversions += 1

    titv_ratio = (transitions / transversions) if transversions > 0 else None
    warnings: list[str] = []
    if retained_calls == 0:
        warnings.append("No variant calls passed filtering thresholds.")
    if titv_ratio is not None and not (metadata.min_titv_ratio <= titv_ratio <= metadata.max_titv_ratio):
        warnings.append(
            f"Observed Ti/Tv ratio ({titv_ratio:.2f}) falls outside expected range "
            f"[{metadata.min_titv_ratio:.2f}, {metadata.max_titv_ratio:.2f}]."
        )
    low_depth_samples = [
        s["sample_id"]
        for s in samples
        if s["mean_depth"] is not None and s["mean_depth"] < metadata.min_mean_depth
    ]
    if low_depth_samples:
        warnings.append(f"{len(low_depth_samples)} sample(s) fell below min_mean_depth={metadata.min_mean_depth:.1f}.")
    contaminated_samples = [
        s["sample_id"]
        for s in samples
        if s["contamination_estimate"] is not None and s["contamination_estimate"] > metadata.max_contamination_estimate
    ]
    if contaminated_samples:
        warnings.append(
            f"{len(contaminated_samples)} sample(s) exceeded max_contamination_estimate={metadata.max_contamination_estimate:.3f}."
        )
    batch_audit = check_batch_confounding(samples)
    if batch_audit["confounded"]:
        warnings.append("Condition and batch appear completely confounded across genomic samples.")

    sorted_genes = sorted(gene_carriers)
    burden_rows = [[gene] + [gene_sample_counts.get((gene, sid), 0) for sid in sample_ids] for gene in sorted_genes]
    derived_burden_bytes = rows_to_csv_bytes(["gene_symbol", *sample_ids], burden_rows)

    contrasts = _compute_burden_contrasts(
        gene_list=sorted_genes,
        gene_carriers=gene_carriers,
        condition_by_sample=condition_by_sample,
        contrasts=metadata.contrasts,
        fdr_threshold=metadata.fdr_threshold,
        min_carriers_per_group=metadata.min_carriers_per_group,
    )
    mqc_carriers = {
        gene: sorted(gene_carriers[gene])
        for gene in sorted_genes
        if gene.upper() in MQC_STRESS_PATHWAY_GENES
    }

    qc_status = (
        "blocked_no_passing_variants"
        if retained_calls == 0
        else ("review_required" if warnings else "qc_passed")
    )
    return {
        "modality": "genomics",
        "epistemological_status": "estimated",
        "derived_gene_burden_bytes": derived_burden_bytes,
        "qc_report": {
            "status": qc_status,
            "data_level": metadata.data_level,
            "sample_count": len(samples),
            "total_variant_rows": total_calls,
            "retained_variant_rows": retained_calls,
            "filtered_variant_rows": total_calls - retained_calls,
            "filter_reason_counts": dict(filter_reasons),
            "unique_mutated_genes": len(sorted_genes),
            "ti_tv_audit": {
                "transitions": transitions,
                "transversions": transversions,
                "ti_tv_ratio": titv_ratio,
            },
            "mean_variant_depth": (sum(depths) / len(depths)) if depths else None,
            "median_vaf": sorted(vafs)[len(vafs) // 2] if vafs else None,
            "low_depth_samples": low_depth_samples,
            "contaminated_samples": contaminated_samples,
            "per_sample_retained_calls": {sid: per_sample_pass.get(sid, 0) for sid in sample_ids},
            "batch_audit": batch_audit,
            "warnings": warnings,
        },
        "result_report": {
            "contrasts": contrasts,
            "mqc_pathway_gene_carriers": mqc_carriers,
            "variant_penetrance_or_causality_inferred": False,
            "prohibited_inferences": list(spec.prohibited_inferences),
            "calibration_gate": {
                "status": "blocked",
                "eligible_for_parameter_calibration": False,
                "reason": "DNA variant burden does not measure kinetic rate parameters or calibrate MQC/mtUPR models.",
            },
            "clinical_use_authorized": False,
        },
        "sample_manifest": samples,
    }

