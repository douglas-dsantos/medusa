from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from typing import Any

import numpy as np
from scipy.stats import hypergeom

from .contracts import SampleRecord, TranscriptomicsMetadata

ENGINE_VERSION = "1.0.0"
MAX_SAMPLES = 300
MAX_GENES = 50_000

# Candidate expression panels, not validated pathway-activity classifiers.
SIGNATURES: dict[str, dict[str, Any]] = {
    "ISR_ATF4_RESPONSE_CANDIDATE": {
        "label": "Integrated stress response / ATF4-associated transcript context",
        "genes": ["ATF3", "ASNS", "CHAC1", "DDIT3", "SLC7A11", "TRIB3", "PPP1R15A"],
        "candidate_model_proxy": "isr_activity",
        "limitation": "Transcript abundance does not measure eIF2alpha phosphorylation, ATF4 translation or protein activity.",
    },
    "MTUPR_PROTEOSTASIS_CANDIDATE": {
        "label": "Mitochondrial proteostasis / mtUPR-associated transcript context",
        "genes": ["ATF5", "HSPD1", "HSPE1", "HSPA9", "LONP1", "CLPP", "DNAJA3"],
        "candidate_model_proxy": "mtupr_program",
        "limitation": "This candidate panel is not a validated mtUPR activity score and does not measure chaperone/protease activity.",
    },
    "MITO_IMPORT_ISR_CONTEXT_CANDIDATE": {
        "label": "Mitochondrial import / OMA1-DELE1-HRI transcript context",
        "genes": ["OMA1", "DELE1", "EIF2AK1", "DAP3"],
        "candidate_model_proxy": "import_competence",
        "limitation": "The axis depends on proteolytic cleavage and kinase/phosphorylation events that transcript abundance cannot resolve.",
    },
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def analysis_digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _read_csv(data: bytes, label: str) -> list[dict[str, str]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} must be UTF-8 encoded") from exc
    try:
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise ValueError(f"{label} has no CSV header")
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError(f"{label} has duplicate column names")
        rows = list(reader)
    except csv.Error as exc:
        raise ValueError(f"{label} is not a valid CSV: {exc}") from exc
    if not rows:
        raise ValueError(f"{label} contains no records")
    return rows


def parse_sample_manifest(data: bytes) -> list[dict[str, Any]]:
    rows = _read_csv(data, "sample_manifest.csv")
    required = {"sample_id", "condition", "biological_replicate_id"}
    missing = sorted(required - set(rows[0]))
    if missing:
        raise ValueError(f"sample_manifest.csv is missing required columns: {', '.join(missing)}")
    samples = [SampleRecord.model_validate(row).model_dump() for row in rows]
    if len(samples) > MAX_SAMPLES:
        raise ValueError(f"sample manifest exceeds the {MAX_SAMPLES}-sample limit")
    ids = [item["sample_id"] for item in samples]
    if len(ids) != len(set(ids)):
        raise ValueError("sample_id values must be unique")
    return samples


def _numeric(value: str, *, gene_id: str, sample_id: str, allow_negative: bool) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"non-numeric expression value for gene {gene_id}, sample {sample_id}") from exc
    if not math.isfinite(number):
        raise ValueError(f"non-finite expression value for gene {gene_id}, sample {sample_id}")
    if not allow_negative and number < 0:
        raise ValueError(f"negative expression value for gene {gene_id}, sample {sample_id}")
    return number


def parse_expression_matrix(
    data: bytes, samples: list[dict[str, Any]], data_level: str
) -> tuple[list[dict[str, Any]], dict[str, list[float]], dict[str, Any]]:
    rows = _read_csv(data, "expression_matrix.csv")
    fieldnames = list(rows[0].keys())
    if "gene_id" not in fieldnames:
        raise ValueError("expression_matrix.csv must contain a gene_id column")
    has_symbol = "gene_symbol" in fieldnames
    sample_ids = [item["sample_id"] for item in samples]
    actual_samples = [name for name in fieldnames if name not in {"gene_id", "gene_symbol"}]
    if set(actual_samples) != set(sample_ids) or len(actual_samples) != len(sample_ids):
        missing = sorted(set(sample_ids) - set(actual_samples))
        extra = sorted(set(actual_samples) - set(sample_ids))
        raise ValueError(f"expression matrix sample columns mismatch; missing={missing}, extra={extra}")
    allow_negative = data_level in {"log2_normalized", "vst", "rlog"}
    if len(rows) > MAX_GENES:
        raise ValueError(f"expression matrix exceeds the {MAX_GENES}-gene limit")

    genes: list[dict[str, Any]] = []
    matrix: dict[str, list[float]] = {sample_id: [] for sample_id in sample_ids}
    seen: set[str] = set()
    symbol_counts: Counter[str] = Counter()
    for row in rows:
        gene_id = (row.get("gene_id") or "").strip()
        if not gene_id:
            raise ValueError("gene_id cannot be empty")
        if gene_id in seen:
            raise ValueError(f"duplicate gene_id: {gene_id}")
        seen.add(gene_id)
        symbol = (row.get("gene_symbol") or "").strip().upper() if has_symbol else ""
        if symbol:
            symbol_counts[symbol] += 1
        values_by_sample = {
            sample_id: _numeric(row.get(sample_id, ""), gene_id=gene_id,
                                sample_id=sample_id, allow_negative=allow_negative)
            for sample_id in sample_ids
        }
        if data_level == "raw_counts":
            for sample_id, value in values_by_sample.items():
                if abs(value - round(value)) > 1e-8:
                    raise ValueError(f"raw_counts must be integer-valued; found fractional value for {gene_id}/{sample_id}")
        genes.append({"gene_id": gene_id, "gene_symbol": symbol or None})
        for sample_id in sample_ids:
            matrix[sample_id].append(values_by_sample[sample_id])

    unique_symbol_map = {
        item["gene_id"]: item["gene_symbol"]
        for item in genes
        if item["gene_symbol"] and symbol_counts[item["gene_symbol"]] == 1
    }
    ambiguous_symbols = sorted(symbol for symbol, count in symbol_counts.items() if count > 1)
    return genes, matrix, {
        "gene_count": len(genes),
        "sample_count": len(sample_ids),
        "gene_symbol_column_present": has_symbol,
        "unique_gene_symbol_count": len(unique_symbol_map),
        "ambiguous_gene_symbols_excluded": ambiguous_symbols,
        "unique_gene_id_to_symbol": unique_symbol_map,
    }


def build_sample_qc(samples: list[dict[str, Any]], matrix: dict[str, list[float]], data_level: str) -> dict[str, Any]:
    sample_reports = []
    for sample in samples:
        values = np.asarray(matrix[sample["sample_id"]], dtype=float)
        if values.size == 0 or not np.isfinite(values).all():
            raise ValueError(f"sample {sample['sample_id']} contains no finite expression values")
        total = float(values.sum())
        detected = int(np.count_nonzero(values > 0))
        zero_fraction = float(np.mean(values == 0))
        sample_reports.append({
            "sample_id": sample["sample_id"],
            "condition": sample["condition"],
            "biological_replicate_id": sample["biological_replicate_id"],
            "batch": sample.get("batch"),
            "feature_count": int(values.size),
            "detected_features_gt_zero": detected,
            "zero_fraction": zero_fraction,
            "sum_expression_values_descriptive_only": total,
            "median_expression": float(np.median(values)),
            "p95_expression": float(np.quantile(values, 0.95)),
        })
    condition_groups: dict[str, dict[str, Any]] = {}
    for condition in sorted({item["condition"] for item in samples}):
        group = [item for item in samples if item["condition"] == condition]
        condition_groups[condition] = {
            "sample_count": len(group),
            "distinct_biological_replicates": len({item["biological_replicate_id"] for item in group}),
            "technical_replicate_records": sum(1 for item in group if item.get("technical_replicate_id")),
            "batches": sorted({item["batch"] for item in group if item.get("batch")}),
        }
    return {
        "status": "review_required" if any(item["zero_fraction"] == 1.0 for item in sample_reports) else "descriptive_qc_completed",
        "data_level": data_level,
        "sample_count": len(sample_reports),
        "feature_count": len(next(iter(matrix.values()))) if matrix else 0,
        "samples": sample_reports,
        "conditions": condition_groups,
        "automatic_sample_exclusion": False,
        "interpretation": "Descriptive QC only. No sample is automatically removed; thresholds and exclusions require assay-specific, predeclared review.",
    }


def validate_contrasts(metadata: TranscriptomicsMetadata, samples: list[dict[str, Any]]) -> dict[str, Any]:
    conditions = {item["condition"] for item in samples}
    contrast_report = []
    for contrast in metadata.contrasts:
        if contrast.numerator_condition not in conditions or contrast.denominator_condition not in conditions:
            raise ValueError(f"contrast {contrast.contrast_id} refers to a condition absent from the sample manifest")
        numerator = [x for x in samples if x["condition"] == contrast.numerator_condition]
        denominator = [x for x in samples if x["condition"] == contrast.denominator_condition]
        n_num = len({x["biological_replicate_id"] for x in numerator})
        n_den = len({x["biological_replicate_id"] for x in denominator})
        contrast_report.append({
            "contrast_id": contrast.contrast_id,
            "estimand_label": f"{contrast.numerator_condition} vs {contrast.denominator_condition}",
            "numerator_sample_count": len(numerator),
            "denominator_sample_count": len(denominator),
            "numerator_biological_replicates": n_num,
            "denominator_biological_replicates": n_den,
            "replicate_balance_flag": "unbalanced" if n_num != n_den else "balanced_count_only",
            "minimum_two_biological_replicates_each": n_num >= 2 and n_den >= 2,
            "differential_statistics_imported": False,
        })
    return {
        "contrasts": contrast_report,
        "contrast_count": len(contrast_report),
        "note": "This validates contrast labels and replicate structure only; it does not fit a differential-expression model.",
    }


def parse_differential_results(data: bytes, metadata: TranscriptomicsMetadata, genes: list[dict[str, Any]]) -> dict[str, Any]:
    rows = _read_csv(data, "differential_results.csv")
    required = {"gene_id", "contrast_id", "log2FoldChange", "pvalue", "padj"}
    missing = sorted(required - set(rows[0]))
    if missing:
        raise ValueError(f"differential_results.csv is missing required columns: {', '.join(missing)}")
    if not metadata.differential_method or not metadata.differential_method_version or not metadata.differential_design_formula:
        raise ValueError("differential results require differential_method, differential_method_version and differential_design_formula")
    if metadata.multiple_testing_method not in {"Benjamini-Hochberg", "BH"}:
        raise ValueError("differential result import requires declared Benjamini-Hochberg adjusted p-values")
    declared = {item.contrast_id for item in metadata.contrasts}
    if not declared:
        raise ValueError("differential results require at least one declared contrast")
    symbol_by_id = {item["gene_id"]: item.get("gene_symbol") for item in genes}
    seen: set[tuple[str, str]] = set()
    by_contrast: dict[str, list[dict[str, Any]]] = defaultdict(list)
    missing_padj = 0
    for row in rows:
        gene_id = (row.get("gene_id") or "").strip()
        contrast_id = (row.get("contrast_id") or "").strip()
        if not gene_id:
            raise ValueError("differential results contain empty gene_id")
        if gene_id not in symbol_by_id and not metadata.allow_unmatched_differential_gene_ids:
            raise ValueError(f"differential results contain unknown gene_id: {gene_id}")
        if contrast_id not in declared:
            raise ValueError(f"differential results contain undeclared contrast_id: {contrast_id}")
        key = (gene_id, contrast_id)
        if key in seen:
            raise ValueError(f"duplicate differential result row for gene/contrast: {key}")
        seen.add(key)
        try:
            lfc = float(row["log2FoldChange"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid log2FoldChange for {gene_id}/{contrast_id}") from exc
        if not math.isfinite(lfc):
            raise ValueError(f"non-finite log2FoldChange for {gene_id}/{contrast_id}")
        def optional_probability(raw: str, label: str) -> float | None:
            raw = (raw or "").strip()
            if raw.upper() in {"", "NA", "NAN", "NULL"}:
                return None
            try:
                value = float(raw)
            except ValueError as exc:
                raise ValueError(f"invalid {label} for {gene_id}/{contrast_id}") from exc
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{label} must be finite and within [0,1] for {gene_id}/{contrast_id}")
            return value
        def optional_positive_float(raw: str, label: str) -> float | None:
            raw = (raw or "").strip()
            if raw.upper() in {"", "NA", "NAN", "NULL"}:
                return None
            try:
                value = float(raw)
            except ValueError as exc:
                raise ValueError(f"invalid {label} for {gene_id}/{contrast_id}") from exc
            if not math.isfinite(value) or value <= 0.0:
                raise ValueError(f"{label} must be finite and strictly positive for {gene_id}/{contrast_id}")
            return value
        pvalue = optional_probability(row.get("pvalue", ""), "pvalue")
        padj = optional_probability(row.get("padj", ""), "padj")
        lfc_se = optional_positive_float(row.get("lfcSE", ""), "lfcSE") if "lfcSE" in row else None
        if padj is None:
            missing_padj += 1
        supplied_symbol = (row.get("gene_symbol") or "").strip().upper() or None
        matrix_symbol = (symbol_by_id.get(gene_id) or "").strip().upper() or None
        if supplied_symbol and matrix_symbol and supplied_symbol != matrix_symbol:
            raise ValueError(f"gene_symbol mismatch between expression matrix and differential results for {gene_id}")
        symbol = supplied_symbol or matrix_symbol
        by_contrast[contrast_id].append({
            "gene_id": gene_id,
            "gene_symbol": symbol,
            "log2FoldChange": lfc,
            "lfcSE": lfc_se,
            "pvalue": pvalue,
            "padj": padj,
        })
    summaries = []
    for contrast in metadata.contrasts:
        entries = by_contrast.get(contrast.contrast_id, [])
        valid_q = [x for x in entries if x["padj"] is not None]
        significant = [x for x in valid_q if x["padj"] <= metadata.fdr_threshold and abs(x["log2FoldChange"]) >= metadata.absolute_log2_fold_change_threshold]
        up = sum(1 for x in significant if x["log2FoldChange"] > 0)
        down = sum(1 for x in significant if x["log2FoldChange"] < 0)
        summaries.append({
            "contrast_id": contrast.contrast_id,
            "method": metadata.differential_method,
            "method_version": metadata.differential_method_version,
            "design_formula": metadata.differential_design_formula,
            "multiple_testing_method": metadata.multiple_testing_method,
            "rows_imported": len(entries),
            "rows_with_adjusted_p": len(valid_q),
            "rows_without_adjusted_p": len(entries) - len(valid_q),
            "significant_gene_count_at_declared_threshold": len(significant),
            "upregulated_gene_count": up,
            "downregulated_gene_count": down,
            "fdr_threshold": metadata.fdr_threshold,
            "absolute_log2_fold_change_threshold": metadata.absolute_log2_fold_change_threshold,
            "statistics_origin": "externally_computed_and_imported",
        })
    return {
        "status": "external_differential_results_imported",
        "method": metadata.differential_method,
        "method_version": metadata.differential_method_version,
        "design_formula": metadata.differential_design_formula,
        "multiple_testing_method": metadata.multiple_testing_method,
        "total_rows": len(rows),
        "missing_adjusted_p_count": missing_padj,
        "contrasts": summaries,
        "rows_by_contrast": dict(by_contrast),
        "note": "MEDUSA validated and summarized imported statistics; it did not execute Salmon, tximport, DESeq2, edgeR or limma.",
    }


def _bh_adjust(pvalues: list[float]) -> list[float]:
    m = len(pvalues)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [1.0] * m
    running = 1.0
    for reverse_rank in range(m - 1, -1, -1):
        idx = order[reverse_rank]
        rank = reverse_rank + 1
        running = min(running, pvalues[idx] * m / rank)
        adjusted[idx] = min(1.0, running)
    return adjusted


def parse_gmt_bytes(data: bytes) -> dict[str, dict[str, Any]]:
    """Parse a UTF-8 GMT byte payload into validated gene sets keyed by set name."""
    try:
        lines = data.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError("gene_sets.gmt must be UTF-8 encoded") from exc
    parsed: dict[str, dict[str, Any]] = {}
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        parts = line.rstrip("\r\n").split("\t")
        if len(parts) < 3:
            raise ValueError(f"GMT line {line_number} must have set name, description and at least one gene")
        name = parts[0].strip()
        description = parts[1].strip()
        genes = list(dict.fromkeys(g.strip().upper() for g in parts[2:] if g.strip()))
        if not name or name in parsed:
            raise ValueError(f"GMT line {line_number} has empty or duplicate gene-set name")
        parsed[name] = {
            "description": description,
            "genes": genes,
            "gene_set": set(genes),
        }
    if not parsed:
        raise ValueError("gene_sets.gmt contains no gene sets")
    return parsed


def parse_gmt_and_run_ora(
    data: bytes,
    differential_report: dict[str, Any],
    contrast_id: str,
    universe_symbols: set[str],
    fdr_threshold: float,
    lfc_threshold: float,
) -> dict[str, Any]:
    parsed_gmt = parse_gmt_bytes(data)
    sets: dict[str, set[str]] = {name: entry["gene_set"] for name, entry in parsed_gmt.items()}
    rows_by_contrast = differential_report.get("rows_by_contrast", {})
    if contrast_id not in rows_by_contrast:
        raise ValueError(f"differential results do not contain contrast {contrast_id}")
    selected = {
        (row.get("gene_symbol") or "").upper()
        for row in rows_by_contrast[contrast_id]
        if row.get("gene_symbol") and row.get("padj") is not None
        and row["padj"] <= fdr_threshold
        and abs(row["log2FoldChange"]) >= lfc_threshold
    }
    selected &= universe_symbols
    n_universe = len(universe_symbols)
    n_selected = len(selected)
    results = []
    for name, raw_set in sets.items():
        pathway = raw_set & universe_symbols
        k = len(pathway & selected)
        K = len(pathway)
        if K == 0 or n_selected == 0:
            pvalue = 1.0
        else:
            pvalue = float(hypergeom.sf(k - 1, n_universe, K, n_selected)) if k > 0 else 1.0
        results.append({"gene_set": name, "overlap_count": k, "gene_set_size_in_universe": K,
                        "selected_gene_count": n_selected, "universe_gene_count": n_universe,
                        "pvalue": pvalue, "overlap_symbols": sorted(pathway & selected)})
    qvalues = _bh_adjust([x["pvalue"] for x in results])
    for result, qvalue in zip(results, qvalues):
        result["padj_bh"] = qvalue
    results.sort(key=lambda x: (x["padj_bh"], x["pvalue"], x["gene_set"]))
    return {
        "status": "exploratory_ora_completed",
        "method": "one_sided_hypergeometric_over_representation",
        "multiple_testing": "Benjamini-Hochberg across supplied gene sets",
        "contrast_id": contrast_id,
        "fdr_threshold": fdr_threshold,
        "absolute_log2_fold_change_threshold": lfc_threshold,
        "selected_gene_count": n_selected,
        "universe_definition": "unique, unambiguous gene symbols in the uploaded expression matrix that could be quantified in this assay",
        "universe_gene_count": n_universe,
        "gene_sets_tested": len(results),
        "results": results,
        "limitations": [
            "ORA is exploratory and does not establish pathway activation or causality.",
            "Results depend on the supplied GMT release, license, identifier mapping and tested-gene universe.",
            "Correlated genes and overlapping gene sets are not modeled as independent biological mechanisms.",
            "A ranked gene-set method such as GSEA/fgsea may answer a different question and is not implemented in this API workflow.",
        ],
    }


def score_candidate_signatures(
    genes: list[dict[str, Any]], matrix: dict[str, list[float]], samples: list[dict[str, Any]],
    data_level: str, reference_condition: str | None,
) -> dict[str, Any]:
    if data_level not in {"log2_normalized", "vst", "rlog"}:
        return {"status": "not_computed_incompatible_data_level", "scores": [],
                "reason": "Candidate standardized expression scores require log2_normalized, vst or rlog expression values."}
    if not reference_condition:
        return {"status": "not_computed_reference_condition_missing", "scores": [], "reason": "No explicit reference_condition was declared."}
    if reference_condition not in {item["condition"] for item in samples}:
        raise ValueError("reference_condition is absent from the sample manifest")
    symbol_to_idx: dict[str, int] = {}
    duplicates: set[str] = set()
    for idx, gene in enumerate(genes):
        symbol = gene.get("gene_symbol")
        if not symbol:
            continue
        if symbol in symbol_to_idx:
            duplicates.add(symbol)
        else:
            symbol_to_idx[symbol] = idx
    for symbol in duplicates:
        symbol_to_idx.pop(symbol, None)
    reference_samples = [x["sample_id"] for x in samples if x["condition"] == reference_condition]
    if len(reference_samples) < 2:
        return {"status": "insufficient_reference_replicates", "scores": [],
                "reference_condition": reference_condition,
                "reference_sample_count": len(reference_samples)}
    scores = []
    signature_summary = []
    for signature_id, spec in SIGNATURES.items():
        available = [gene for gene in spec["genes"] if gene in symbol_to_idx]
        missing = sorted(set(spec["genes"]) - set(available))
        usable: list[tuple[str, int, float, float]] = []
        for symbol in available:
            idx = symbol_to_idx[symbol]
            ref_values = np.asarray([matrix[sid][idx] for sid in reference_samples], dtype=float)
            sd = float(np.std(ref_values, ddof=1))
            if not math.isfinite(sd) or sd <= 1e-12:
                continue
            usable.append((symbol, idx, float(np.mean(ref_values)), sd))
        signature_ok = len(usable) >= 3
        signature_summary.append({
            "signature_id": signature_id,
            "label": spec["label"],
            "candidate_model_proxy": spec["candidate_model_proxy"],
            "candidate_panel": True,
            "available_genes": available,
            "missing_genes": missing,
            "constant_or_nonestimable_reference_genes": sorted(set(available) - {x[0] for x in usable}),
            "usable_gene_count": len(usable),
            "minimum_usable_genes": 3,
            "score_status": "computable" if signature_ok else "insufficient_panel_coverage_or_reference_variance",
            "limitation": spec["limitation"],
        })
        if not signature_ok:
            continue
        for sample in samples:
            sample_id = sample["sample_id"]
            z_values = [(matrix[sample_id][idx] - mean) / sd for _, idx, mean, sd in usable]
            scores.append({
                "signature_id": signature_id,
                "sample_id": sample_id,
                "condition": sample["condition"],
                "biological_replicate_id": sample["biological_replicate_id"],
                "expression_score_mean_z": float(np.mean(z_values)),
                "genes_contributing": len(z_values),
                "reference_condition": reference_condition,
                "score_type": "candidate_standardized_transcript_expression_score",
            })
    return {
        "status": "candidate_scores_computed" if scores else "no_candidate_scores_computable",
        "reference_condition": reference_condition,
        "reference_sample_count": len(reference_samples),
        "signature_definitions": signature_summary,
        "scores": scores,
        "interpretation": "These are exploratory transcript-expression summaries, not pathway activity, protein abundance, phosphorylation, protease cleavage, mitochondrial function or validated biomarkers.",
    }


def build_model_bridge(signature_report: dict[str, Any], model_version_ids: list[str]) -> dict[str, Any]:
    mappings = []
    if signature_report.get("scores"):
        computable = {x["signature_id"] for x in signature_report.get("signature_definitions", []) if x.get("score_status") == "computable"}
        for signature_id, spec in SIGNATURES.items():
            if signature_id in computable:
                mappings.append({
                    "signature_id": signature_id,
                    "candidate_model_proxy": spec["candidate_model_proxy"],
                    "mapping_status": "interpretive_only_not_calibration",
                    "rationale": spec["limitation"],
                })
    return {
        "status": "interpretive_mapping_only" if mappings else "no_signature_mapping_available",
        "model_version_ids": model_version_ids,
        "candidate_mappings": mappings,
        "numeric_state_updates": False,
        "parameter_calibration_performed": False,
        "automatic_causal_inference": False,
        "note": "Expression scores and simulated latent-state proxies are different constructs. No direct comparison, fitting or validation is performed by this bridge.",
    }


def build_calibration_gate(metadata: TranscriptomicsMetadata, dataset: dict[str, Any],
                           samples: list[dict[str, Any]], artifact_manifest: dict[str, Any],
                           differential_report: dict[str, Any] | None) -> dict[str, Any]:
    conditions = {x["condition"] for x in samples}
    replicate_gaps = []
    for condition in sorted(conditions):
        distinct = len({x["biological_replicate_id"] for x in samples if x["condition"] == condition})
        if distinct < 2:
            replicate_gaps.append({"condition": condition, "distinct_biological_replicates": distinct})
    blockers = [
        "The import workflow does not fit or calibrate MQC/mtUPR model parameters.",
        "Transcript abundance and candidate expression scores do not directly measure protein activity, phosphorylation, proteolytic cleavage, OCR, ATP/ADP, membrane potential or mitophagy flux.",
        "No validated observation function maps these transcript signatures to the integrated model's latent states or parameters.",
        "No paired orthogonal functional readouts have been declared for model-state calibration.",
        "Structural/practical identifiability, parameter uncertainty and calibration design have not been demonstrated for this dataset/model pairing.",
        "An independent dataset and predeclared external-validation protocol have not been supplied.",
    ]
    if not differential_report:
        blockers.append("No externally computed differential-expression results with method/version/design provenance were supplied.")
    if replicate_gaps:
        blockers.append("At least one condition has fewer than two distinct biological replicate identifiers; this is a review flag, not a universal sample-size rule.")
    if metadata.analysis_plan_status != "predeclared":
        blockers.append("Analysis plan is marked exploratory_posthoc rather than predeclared.")
    if dataset.get("source_type") != "synthetic" and dataset.get("access_status") != "approved":
        blockers.append("Dataset access status is not approved.")
    return {
        "status": "blocked",
        "eligible_for_parameter_calibration": False,
        "blockers": blockers,
        "replicate_structure_review_flags": replicate_gaps,
        "artifact_count": len(artifact_manifest),
        "data_scope": dataset.get("source_type"),
        "decision": "No parameter fitting, no calibration and no validation claims are authorized by this workflow.",
    }


def execute_transcriptomics_pipeline(
    *, metadata: TranscriptomicsMetadata, sample_manifest_bytes: bytes,
    expression_matrix_bytes: bytes, dataset_context: dict[str, Any],
    differential_results_bytes: bytes | None = None, gene_sets_bytes: bytes | None = None,
    ora_all_contrasts: bool = False,
) -> dict[str, Any]:
    samples = parse_sample_manifest(sample_manifest_bytes)
    genes, matrix, gene_report = parse_expression_matrix(expression_matrix_bytes, samples, metadata.data_level)
    qc = build_sample_qc(samples, matrix, metadata.data_level)
    contrast_report = validate_contrasts(metadata, samples)
    differential = None
    if differential_results_bytes is not None:
        differential = parse_differential_results(differential_results_bytes, metadata, genes)
    elif metadata.differential_method or metadata.differential_method_version or metadata.differential_design_formula:
        raise ValueError("differential method metadata was supplied without differential_results.csv")
    signatures = score_candidate_signatures(genes, matrix, samples, metadata.data_level, metadata.reference_condition)
    universe_symbols = set(gene_report["unique_gene_id_to_symbol"].values())
    if differential is not None:
        if metadata.allow_unmatched_differential_gene_ids:
            matrix_gene_ids = {item["gene_id"] for item in genes}
            outside_gene_ids: set[str] = set()
            external_symbols: set[str] = set()
            outside_rows_by_contrast: dict[str, int] = {}
            for cid, cid_rows in (differential.get("rows_by_contrast") or {}).items():
                outside_count = 0
                for drow in cid_rows:
                    gid = drow.get("gene_id")
                    if gid and gid not in matrix_gene_ids:
                        outside_gene_ids.add(gid)
                        outside_count += 1
                        sym = (drow.get("gene_symbol") or "").strip().upper()
                        if sym:
                            external_symbols.add(sym)
                outside_rows_by_contrast[cid] = outside_count
            universe_symbols = universe_symbols | external_symbols
            differential["gene_universe_mode"] = "expression_matrix_and_external_differential_symbols"
            differential["unmatched_differential_gene_ids_count"] = len(outside_gene_ids)
            differential["outside_expression_matrix_rows_by_contrast"] = outside_rows_by_contrast
            differential["expanded_ora_universe_symbol_count"] = len(universe_symbols)
        else:
            differential["gene_universe_mode"] = "expression_matrix_only"
            differential["unmatched_differential_gene_ids_count"] = 0
    gene_report = {key: value for key, value in gene_report.items() if key != "unique_gene_id_to_symbol"}
    enrichment = None
    if gene_sets_bytes is not None:
        if differential is None:
            raise ValueError("gene-set enrichment requires imported differential_results.csv")
        if not metadata.gene_set_library_name:
            raise ValueError("gene-set enrichment requires gene_set_library_name/version/license metadata")
        contrast_ids = [item.contrast_id for item in metadata.contrasts]
        unique_contrasts = set(contrast_ids)
        if not ora_all_contrasts and len(unique_contrasts) != 1:
            raise ValueError("this ORA endpoint requires exactly one declared contrast per upload")
        if len(unique_contrasts) == 1:
            enrichment = parse_gmt_and_run_ora(
                gene_sets_bytes, differential, next(iter(unique_contrasts)), universe_symbols,
                metadata.fdr_threshold, metadata.absolute_log2_fold_change_threshold,
            )
        else:
            from .attenuation import evaluate_multi_contrast_ora
            enrichment = evaluate_multi_contrast_ora(
                gene_sets_bytes, differential, contrast_ids, universe_symbols,
                metadata.fdr_threshold, metadata.absolute_log2_fold_change_threshold,
            )
    elif metadata.gene_set_library_name:
        raise ValueError("gene-set library metadata was supplied without gene_sets.gmt")

    model_bridge = build_model_bridge(signatures, metadata.model_version_ids)
    calibration_gate = build_calibration_gate(metadata, dataset_context, samples, {}, differential)
    # Do not retain per-gene differential rows in the JSON report; the original file is stored as a hashed artifact.
    if differential is not None:
        differential_summary = {key: value for key, value in differential.items() if key != "rows_by_contrast"}
    else:
        differential_summary = {"status": "not_supplied", "statistics_computed_by_medusa": False}
    return {
        "engine_version": ENGINE_VERSION,
        "metadata": metadata.model_dump(mode="json"),
        "sample_manifest": samples,
        "gene_identity": gene_report,
        "qc_report": qc,
        "contrast_report": contrast_report,
        "differential_report": differential_summary,
        "signature_report": signatures,
        "enrichment_report": enrichment or {"status": "not_requested"},
        "model_bridge_report": model_bridge,
        "calibration_gate": calibration_gate,
        "scientific_scope": {
            "differential_statistics_computed_by_medusa": False,
            "raw_read_quantification_computed_by_medusa": False,
            "parameter_calibration_performed": False,
            "data_are_synthetic_only": dataset_context.get("source_type") == "synthetic",
            "clinical_use_authorized": False,
            "patient_data_supported": False,
        },
    }
