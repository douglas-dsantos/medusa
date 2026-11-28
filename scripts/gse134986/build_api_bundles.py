#!/usr/bin/env python3
"""Build MEDUSA import bundles with source separation and input-artifact verification."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from medusa.transcriptomics.contracts import TranscriptomicsMetadata
from medusa.transcriptomics.gse134986.acquisition import validate_supplementary_csv_file
from medusa.transcriptomics.pipeline import SIGNATURES

SPECS = [
    {"table": "1", "slug": "SUPPTABLE1_DOX50_VS_DOX0", "contrast_id": "control_dox50_vs_dox0",
     "perturbation": "control", "numerator": "CONTROL__DOX_50", "denominator": "CONTROL__DOX_0",
     "computed": "supp_table_1_dox50_vs_dox0.csv",
     "question": "Control-stratum HEK293T doxycycline 50 ug/mL versus 0 ug/mL; two biological replicates per group."},
    {"table": "2", "slug": "SUPPTABLE2_CONTROL_OLIGOMYCIN", "contrast_id": "control_oligomycin_vs_untreated",
     "perturbation": "control", "numerator": "CONTROL__OLIGOMYCIN", "denominator": "CONTROL__UNTREATED",
     "computed": "supp_table_2_control_oligomycin_vs_untreated.csv",
     "question": "Non-targeting control HEK293T oligomycin 1.25 ng/mL for 16 h versus untreated; three biological replicates per group."},
    {"table": "5", "slug": "SUPPTABLE5_OMA1_KD_OLIGOMYCIN", "contrast_id": "oma1_kd_oligomycin_vs_untreated",
     "perturbation": "OMA1_KD", "numerator": "OMA1_KD__OLIGOMYCIN", "denominator": "OMA1_KD__UNTREATED",
     "computed": "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv",
     "question": "OMA1-KD HEK293T oligomycin versus untreated; three biological replicates per group."},
    {"table": "6", "slug": "SUPPTABLE6_DELE1_KD_OLIGOMYCIN", "contrast_id": "dele1_kd_oligomycin_vs_untreated",
     "perturbation": "DELE1_KD", "numerator": "DELE1_KD__OLIGOMYCIN", "denominator": "DELE1_KD__UNTREATED",
     "computed": "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv",
     "question": "DELE1-KD HEK293T oligomycin versus untreated; three biological replicates per group."},
    {"table": "7", "slug": "SUPPTABLE7_HRI_KD_OLIGOMYCIN", "contrast_id": "hri_kd_oligomycin_vs_untreated",
     "perturbation": "HRI_KD", "numerator": "HRI_KD__OLIGOMYCIN", "denominator": "HRI_KD__UNTREATED",
     "computed": "supp_table_7_hri_kd_oligomycin_vs_untreated.csv",
     "question": "HRI-KD HEK293T oligomycin versus untreated; three biological replicates per group."},
]

FACTORIAL_INTERACTION_SPECS = [
    {"perturbation": "OMA1_KD", "contrast_id": "factorial_interaction_OMA1_KD",
     "numerator": "OMA1_KD__OLIGOMYCIN", "denominator": "CONTROL__OLIGOMYCIN",
     "computed": "factorial_interaction_OMA1_KD.csv",
     "question": "Secondary factorial interaction contrast (OMA1_KD x oligomycin) relative to control oligomycin shift."},
    {"perturbation": "DELE1_KD", "contrast_id": "factorial_interaction_DELE1_KD",
     "numerator": "DELE1_KD__OLIGOMYCIN", "denominator": "CONTROL__OLIGOMYCIN",
     "computed": "factorial_interaction_DELE1_KD.csv",
     "question": "Secondary factorial interaction contrast (DELE1_KD x oligomycin) relative to control oligomycin shift."},
    {"perturbation": "HRI_KD", "contrast_id": "factorial_interaction_HRI_KD",
     "numerator": "HRI_KD__OLIGOMYCIN", "denominator": "CONTROL__OLIGOMYCIN",
     "computed": "factorial_interaction_HRI_KD.csv",
     "question": "Secondary factorial interaction contrast (HRI_KD x oligomycin) relative to control oligomycin shift."},
]

FACTORIAL_BASELINE_SPECS = [
    {"perturbation": "OMA1_KD", "contrast_id": "factorial_baseline_OMA1_KD_vs_control",
     "numerator": "OMA1_KD__UNTREATED", "denominator": "CONTROL__UNTREATED",
     "computed": "factorial_baseline_OMA1_KD_vs_control.csv",
     "question": "Basal unstressed knockdown effect (OMA1_KD untreated vs control untreated)."},
    {"perturbation": "DELE1_KD", "contrast_id": "factorial_baseline_DELE1_KD_vs_control",
     "numerator": "DELE1_KD__UNTREATED", "denominator": "CONTROL__UNTREATED",
     "computed": "factorial_baseline_DELE1_KD_vs_control.csv",
     "question": "Basal unstressed knockdown effect (DELE1_KD untreated vs control untreated)."},
    {"perturbation": "HRI_KD", "contrast_id": "factorial_baseline_HRI_KD_vs_control",
     "numerator": "HRI_KD__UNTREATED", "denominator": "CONTROL__UNTREATED",
     "computed": "factorial_baseline_HRI_KD_vs_control.csv",
     "question": "Basal unstressed knockdown effect (HRI_KD untreated vs control untreated)."},
]

EXTRA_CANDIDATE_GENE_SETS: dict[str, tuple[str, list[str]]] = {
    "ISR_ATF4_EXTENDED_CANDIDATE": (
        "medusa_ri6_candidate_panel",
        ["ATF4", "DDIT3", "ATF3", "ASNS", "CHAC1", "TRIB3", "SLC7A11", "PPP1R15A", "SESN2", "MTHFD2", "PSAT1", "PHGDH"],
    ),
    "OXPHOS_NUCLEAR_REFERENCE_SET": (
        "medusa_ri6_reference_panel",
        ["GAPDH", "ACTB", "B2M", "ATP5F1A", "NDUFA9", "SDHA", "UQCRC1", "COX4I1"],
    ),
}


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_rows(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_symbol_lookup(matrix_path: Path, gene_annotation_path: Path | None = None) -> dict[str, str]:
    """Build gene_id -> gene_symbol lookup, prioritizing expression matrix symbols then Ensembl annotation."""
    lookup: dict[str, str] = {}
    if gene_annotation_path is not None and gene_annotation_path.is_file():
        with gene_annotation_path.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                gid = (row.get("gene_id") or "").strip()
                sym = (row.get("gene_symbol") or "").strip()
                if gid and sym:
                    lookup[gid] = sym
    with matrix_path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            gid = (row.get("gene_id") or "").strip()
            sym = (row.get("gene_symbol") or "").strip()
            if gid and sym:
                lookup[gid] = sym
    return lookup


def build_candidate_gene_sets_gmt() -> str:
    """Emit candidate GMT pathways for exploratory ORA alongside imported contrasts."""
    lines: list[str] = []
    for sig_id, spec in SIGNATURES.items():
        genes = [g.strip().upper() for g in spec["genes"] if g.strip()]
        lines.append("\t".join([sig_id, spec["label"], *genes]))
    for set_id, (desc, genes) in EXTRA_CANDIDATE_GENE_SETS.items():
        lines.append("\t".join([set_id, desc, *[g.strip().upper() for g in genes]]))
    return "\n".join(lines) + "\n"


def inspect_published_supplements(
    supplementary_manifest_path: Path,
    *,
    allow_pending_supplements: bool = False,
) -> dict:
    """Validate published supplementary CSVs or record explicit PMC PoW pending status when allowed."""
    if not supplementary_manifest_path.is_file():
        if allow_pending_supplements:
            return {"status": "pending_acquisition", "by_name": {}, "table_statuses": []}
        raise FileNotFoundError(f"Supplementary manifest not found: {supplementary_manifest_path}")

    supplementary_manifest = json.loads(supplementary_manifest_path.read_text(encoding="utf-8"))
    supplementary_by_name = {x.get("filename"): x for x in supplementary_manifest.get("files", [])}
    if len(supplementary_by_name) != 5 and not allow_pending_supplements:
        raise RuntimeError("Published supplementary manifest must contain exactly five unique tables")

    statuses: list[dict] = []
    blocked_pow = False
    pending_missing = False
    for spec in SPECS:
        ref_name = f"1556365_SuppTable{spec['table']}.csv"
        ref_record = supplementary_by_name.get(ref_name)
        if not ref_record:
            if not allow_pending_supplements:
                raise RuntimeError(f"Published supplementary table {ref_name} is absent from the manifest")
            pending_missing = True
            statuses.append({"table": spec["table"], "filename": ref_name, "status": "pending_acquisition"})
            continue
        ref_path = supplementary_manifest_path.parent / ref_name
        if (
            not ref_path.is_file()
            or file_digest(ref_path) != ref_record.get("sha256")
            or ref_path.stat().st_size != int(ref_record.get("size_bytes", -1))
        ):
            if not allow_pending_supplements:
                raise ValueError(f"Published supplementary table missing or modified: {ref_name}")
            pending_missing = True
            statuses.append({"table": spec["table"], "filename": ref_name, "status": "missing_or_modified"})
            continue
        try:
            validate_supplementary_csv_file(ref_path)
            statuses.append({"table": spec["table"], "filename": ref_name, "status": "verified"})
        except ValueError as exc:
            if not allow_pending_supplements:
                raise
            msg = str(exc)
            is_pow = ("Proof-of-Work" in msg) or ("cloudpmc-viewer-pow" in msg) or ("HTML" in msg)
            if is_pow:
                blocked_pow = True
                statuses.append({
                    "table": spec["table"],
                    "filename": ref_name,
                    "status": "blocked_by_pmc_pow_challenge",
                    "detail": msg,
                })
            else:
                raise

    overall = (
        "blocked_by_pmc_pow_challenge" if blocked_pow
        else ("pending_acquisition" if pending_missing else "verified")
    )
    return {"status": overall, "by_name": supplementary_by_name, "table_statuses": statuses}


def _collect_annotated_contrast_rows(
    csv_path: Path,
    contrast_id: str,
    symbol_lookup: dict[str, str],
) -> list[dict]:
    rows: list[dict] = []
    for item in read_rows(csv_path):
        gid = (item.get("gene_id") or "").strip()
        if not gid:
            continue
        rows.append({
            "gene_id": gid,
            "gene_symbol": symbol_lookup.get(gid, ""),
            "contrast_id": contrast_id,
            "log2FoldChange": item.get("log2FoldChange", ""),
            "pvalue": item.get("pvalue", ""),
            "padj": item.get("padj", ""),
        })
    return rows


def build_multi_contrast_ri5_bundle(
    *,
    sample_manifest_out: Path,
    matrix_path: Path,
    analysis_dir: Path,
    output_root: Path,
    dataset_id: str,
    analysis_mode: str,
    quant_manifest: dict,
    quant_manifest_sha: str,
    differential_method_version: str,
    tximport_version: str,
    supplement_audit: dict,
    gene_annotation_path: Path | None = None,
    include_factorial: bool = True,
    include_basal_knockdowns: bool = False,
) -> dict:
    """Create combined multi-contrast GSE134986_MULTI_CONTRAST_RI5_BUNDLE directory and zip archive."""
    bundle_slug = "GSE134986_MULTI_CONTRAST_RI5_BUNDLE"
    bundle_dir = output_root / bundle_slug
    bundle_dir.mkdir(parents=True, exist_ok=True)

    symbol_lookup = load_symbol_lookup(matrix_path, gene_annotation_path)
    contrast_specs: list[dict] = []
    de_rows: list[dict] = []
    per_contrast_rows: dict[str, int] = {}

    for spec in SPECS:
        fpath = analysis_dir / spec["computed"]
        if not fpath.is_file():
            continue
        c_rows = _collect_annotated_contrast_rows(fpath, spec["contrast_id"], symbol_lookup)
        if not c_rows:
            continue
        de_rows.extend(c_rows)
        per_contrast_rows[spec["contrast_id"]] = len(c_rows)
        contrast_specs.append({
            "contrast_id": spec["contrast_id"],
            "numerator_condition": spec["numerator"],
            "denominator_condition": spec["denominator"],
            "question": spec["question"],
        })

    if include_factorial:
        specs_extra = [*FACTORIAL_INTERACTION_SPECS, *(FACTORIAL_BASELINE_SPECS if include_basal_knockdowns else [])]
        for spec in specs_extra:
            fpath = analysis_dir / spec["computed"]
            if not fpath.is_file():
                continue
            c_rows = _collect_annotated_contrast_rows(fpath, spec["contrast_id"], symbol_lookup)
            if not c_rows:
                continue
            de_rows.extend(c_rows)
            per_contrast_rows[spec["contrast_id"]] = len(c_rows)
            contrast_specs.append({
                "contrast_id": spec["contrast_id"],
                "numerator_condition": spec["numerator"],
                "denominator_condition": spec["denominator"],
                "question": spec["question"],
            })

    if len(contrast_specs) < 2:
        raise RuntimeError("Multi-contrast RI5 bundle requires at least two completed DESeq2 contrast CSVs")

    (bundle_dir / "sample_manifest.csv").write_bytes(sample_manifest_out.read_bytes())
    (bundle_dir / "expression_matrix.csv").write_bytes(matrix_path.read_bytes())
    write_rows(
        bundle_dir / "differential_results.csv",
        ["gene_id", "gene_symbol", "contrast_id", "log2FoldChange", "pvalue", "padj"],
        de_rows,
    )
    (bundle_dir / "gene_sets.gmt").write_text(build_candidate_gene_sets_gmt(), encoding="utf-8")

    analysis_id = f"TX-GSE134986-RI5-MULTI-{analysis_mode.upper().replace('-', '_')}"
    metadata = {
        "analysis_id": analysis_id,
        "dataset_id": dataset_id,
        "study_accession": "GSE134986",
        "organism": "Homo sapiens",
        "tissue": "HEK293T cultured cell-line model (not intact tissue)",
        "cell_type": "HEK293T",
        "assay": "3'-Tag RNA-seq",
        "library_protocol": "3'-Tag-seq; commercial kit not specified in study methods",
        "data_level": "log2_normalized",
        "quantification_method": "salmon",
        "quantification_version": str(quant_manifest.get("version") or "0.14.1"),
        "genome_assembly": "GRCh38",
        "annotation_release": "Ensembl 97",
        "normalization_method": "GEO submitter-provided normalized counts",
        "transformation_method": "log2(x + 1), applied by MEDUSA RI4",
        "reference_condition": "CONTROL__UNTREATED",
        "contrasts": contrast_specs,
        "differential_method": "DESeq2",
        "differential_method_version": differential_method_version,
        "differential_design_formula": "~ condition (per-stratum pairwise) + ~ perturbation + condition + perturbation:condition (secondary factorial interaction)",
        "multiple_testing_method": "Benjamini-Hochberg",
        "fdr_threshold": 0.05,
        "absolute_log2_fold_change_threshold": 0.0,
        "analysis_plan_status": "predeclared",
        "analysis_plan_reference": "docs/gse134986/contrast_plan_v1.json",
        "gene_set_library_name": "medusa_candidate_mitochondrial_isr_panels",
        "gene_set_library_version": "4.95.0-RI6",
        "gene_set_license_reference": "Internal candidate pathway panel (CC0); exploratory only",
        "model_version_ids": ["MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0"],
        "evidence_claim_ids": [],
        "variable_context_codes": [],
        "allow_unmatched_differential_gene_ids": True,
    }
    TranscriptomicsMetadata.model_validate(metadata)
    (bundle_dir / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    artifact_hashes = {
        name: file_digest(bundle_dir / name)
        for name in ("sample_manifest.csv", "expression_matrix.csv", "differential_results.csv", "gene_sets.gmt", "metadata.json")
    }
    provenance_payload = {
        "schema": "medusa.gse134986.multi_contrast_ri5_bundle.v1",
        "analysis_id": analysis_id,
        "analysis_mode": analysis_mode,
        "published_supplements_status": supplement_audit["status"],
        "published_table_statuses": supplement_audit["table_statuses"],
        "quant_manifest_sha256": quant_manifest_sha,
        "tximport_version": tximport_version,
        "differential_method_version": differential_method_version,
        "per_contrast_rows": per_contrast_rows,
        "artifact_hashes": artifact_hashes,
        "source_separation_note": "GEO normalized counts feed matrix QC/signatures only; DE estimates originate from Salmon + tximport + DESeq2 with opt-in allow_unmatched_differential_gene_ids=true.",
        "calibration_performed": False,
        "clinical_use_authorized": False,
    }
    (bundle_dir / "provenance_manifest.json").write_text(json.dumps(provenance_payload, indent=2) + "\n", encoding="utf-8")

    bundle_zip = output_root / f"{bundle_slug}.zip"
    with zipfile.ZipFile(bundle_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for child in sorted(bundle_dir.iterdir()):
            if child.is_file():
                archive.write(child, child.name)

    return {
        "status": "bundle_ready",
        "bundle": bundle_zip.name,
        "bundle_path": str(bundle_zip),
        "bundle_dir": str(bundle_dir),
        "bundle_sha256": file_digest(bundle_zip),
        "analysis_id": analysis_id,
        "dataset_id": dataset_id,
        "published_supplements_status": supplement_audit["status"],
        "contrast_count": len(contrast_specs),
        "differential_gene_rows": len(de_rows),
        "per_contrast_rows": per_contrast_rows,
        "artifact_hashes": artifact_hashes,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample-manifest", required=True)
    parser.add_argument("--log2-matrix", required=True)
    parser.add_argument("--matrix-manifest", required=True)
    parser.add_argument("--quant-manifest", required=True)
    parser.add_argument("--supplementary-manifest", required=True)
    parser.add_argument("--analysis-dir", required=True)
    parser.add_argument("--analysis-mode", choices=["historical-strict", "modern-reanalysis"], required=True)
    parser.add_argument("--outdir", required=True)
    parser.add_argument("--dataset-id", default="GSE134986")
    parser.add_argument("--gene-annotation", default=None)
    parser.add_argument("--allow-pending-supplements", action="store_true")
    parser.add_argument("--build-multi-contrast-ri5", action="store_true")
    args = parser.parse_args()

    sample_path = Path(args.sample_manifest)
    matrix_path = Path(args.log2_matrix)
    matrix_manifest_path = Path(args.matrix_manifest)
    quant_manifest_path = Path(args.quant_manifest)
    supplementary_manifest_path = Path(args.supplementary_manifest)
    analysis_dir = Path(args.analysis_dir)
    output_root = Path(args.outdir)
    output_root.mkdir(parents=True, exist_ok=True)
    gene_annotation_path = (
        Path(args.gene_annotation)
        if args.gene_annotation
        else analysis_dir.parents[1] / "reference" / "ensembl_97" / "gene_annotation.tsv"
    )

    samples = read_rows(sample_path)
    matrix_manifest = json.loads(matrix_manifest_path.read_text(encoding="utf-8"))
    quant_manifest = json.loads(quant_manifest_path.read_text(encoding="utf-8"))
    if file_digest(matrix_path) != matrix_manifest.get("log2_matrix", {}).get("sha256"):
        raise ValueError("Log2 matrix hash does not match combined matrix manifest")
    if len(samples) != 28 or len({x["sample_id"] for x in samples}) != 28:
        raise ValueError("Expected exactly 28 unique GSM samples")
    quant_samples = quant_manifest.get("samples", [])
    if len(quant_samples) != 28 or {x.get("sample_id") for x in quant_samples} != {x["sample_id"] for x in samples}:
        raise ValueError("Quantification manifest does not cover the exact 28 samples")
    for sample in quant_samples:
        quant_file = Path(sample.get("quant_sf", ""))
        if not quant_file.is_file() or file_digest(quant_file) != sample.get("quant_sf_sha256"):
            raise ValueError(f"quant.sf missing or modified for {sample.get('sample_id')}")
        fastq_artifacts = sample.get("input_fastq_artifacts", [])
        if not fastq_artifacts:
            raise ValueError(f"FASTQ input provenance missing for {sample.get('sample_id')}")
        for artifact in fastq_artifacts:
            fastq_path = Path(artifact.get("path", ""))
            if (not fastq_path.is_file()
                    or file_digest(fastq_path) != artifact.get("sha256")
                    or fastq_path.stat().st_size != int(artifact.get("size_bytes", -1))):
                raise ValueError(f"FASTQ input missing or modified for {sample.get('sample_id')}: {fastq_path}")

    supplement_audit = inspect_published_supplements(
        supplementary_manifest_path,
        allow_pending_supplements=args.allow_pending_supplements,
    )
    supplementary_by_name = supplement_audit["by_name"]

    with matrix_path.open(encoding="utf-8-sig", newline="") as stream:
        header = next(csv.reader(stream))
    expected_samples = {x["sample_id"] for x in samples}
    if len(header[2:]) != len(expected_samples) or set(header[2:]) != expected_samples:
        raise ValueError("Log2 matrix sample columns do not exactly match GEO sample manifest")

    versions_path = analysis_dir / "software_versions.csv"
    summary_path = analysis_dir / "replication_run_summary.csv"
    if not versions_path.is_file() or not summary_path.is_file():
        raise RuntimeError("DESeq2 software_versions.csv and replication_run_summary.csv are required")
    version_rows = read_rows(versions_path)
    summary_rows = read_rows(summary_path)
    if len(version_rows) != 1 or len(summary_rows) != 5:
        raise RuntimeError("Expected one software-version record and five paper-linked DESeq2 contrasts")
    versions = version_rows[0]
    differential_method_version = versions.get("DESeq2")
    tximport_version = versions.get("tximport")
    if not differential_method_version or not tximport_version:
        raise RuntimeError("DESeq2 and tximport versions must be declared")

    # The expression matrix and DE result tables are intentionally separate branches:
    # GEO submitter-normalized matrices feed descriptive/signature work, while DESeq2
    # estimates come from Salmon quant.sf via tximport. Metadata says so explicitly.
    sample_rows = []
    for row in samples:
        perturbation = row["perturbation"].strip().upper()
        condition = row["condition"].strip().upper()
        bio_id = f"{perturbation}_{condition}_{row.get('replicate_number') or row['sample_id']}"
        sample_rows.append({"sample_id": row["sample_id"], "condition": f"{perturbation}__{condition}",
                            "biological_replicate_id": bio_id})
    sample_manifest_out = output_root / "api_sample_manifest.csv"
    write_rows(sample_manifest_out, ["sample_id", "condition", "biological_replicate_id"], sample_rows)
    matrix_bytes = matrix_path.read_bytes()
    quant_manifest_sha = file_digest(quant_manifest_path)
    matrix_sha = file_digest(matrix_path)

    bundle_records = []
    for spec in SPECS:
        result_path = analysis_dir / spec["computed"]
        if not result_path.is_file():
            bundle_records.append({"table": spec["table"], "status": "analysis_output_missing", "path": str(result_path)})
            continue
        result_rows = read_rows(result_path)
        out_rows = []
        for result in result_rows:
            gene_id = (result.get("gene_id") or "").strip()
            if not gene_id:
                continue
            out_rows.append({"gene_id": gene_id, "contrast_id": spec["contrast_id"],
                             "log2FoldChange": result.get("log2FoldChange", ""),
                             "pvalue": result.get("pvalue", ""), "padj": result.get("padj", "")})
        if not out_rows:
            raise RuntimeError(f"No valid differential-expression rows for Supplementary Table {spec['table']}")

        bundle_dir = output_root / spec["slug"]
        bundle_dir.mkdir(parents=True, exist_ok=True)
        (bundle_dir / "sample_manifest.csv").write_bytes(sample_manifest_out.read_bytes())
        (bundle_dir / "expression_matrix.csv").write_bytes(matrix_bytes)
        write_rows(bundle_dir / "differential_results.csv",
                   ["gene_id", "contrast_id", "log2FoldChange", "pvalue", "padj"], out_rows)

        result_source_sha256 = file_digest(analysis_dir / spec["computed"])
        published_record = supplementary_by_name.get(
            f"1556365_SuppTable{spec['table']}.csv",
            {"filename": f"1556365_SuppTable{spec['table']}.csv", "sha256": None, "size_bytes": 0, "url": None},
        )
        metadata = {
            "analysis_id": f"TX-GSE134986-{spec['slug']}",
            "dataset_id": args.dataset_id,
            "study_accession": "GSE134986",
            "organism": "Homo sapiens",
            "tissue": None,
            "biological_context": "HEK293T cultured cell-line model; not an intact tissue specimen",
            "cell_type": "HEK293T",
            "assay": "3'-Tag RNA-seq",
            "library_protocol": "3'-Tag-seq; commercial kit not specified in the study methods",
            "analysis_mode": args.analysis_mode,
            "expression_matrix_source": {
                "accession": "GSE134986",
                "data_level": "log2_normalized",
                "source_file": "GEO submitter-provided normalized gene-level matrix",
                "normalization_method": "GEO submitter-provided normalized counts",
                "transformation": "log2(x + 1), applied by MEDUSA RI4",
                "sha256": matrix_sha,
                "allowed_role": "descriptive QC and exploratory expression signatures only",
            },
            "quantification_provenance": {
                "quant_manifest_sha256": quant_manifest_sha,
                "run_accessions": next((x.get("run_accessions", []) for x in quant_samples if x.get("sample_id") == row["sample_id"]), []),
                "quant_sf_sha256": next((x.get("quant_sf_sha256") for x in quant_samples if x.get("sample_id") == row["sample_id"]), None),
                "fastq_input_artifacts": [
                    {"filename": Path(f.get("path", "")).name, "sha256": f.get("sha256"),
                     "md5": f.get("md5"), "size_bytes": f.get("size_bytes")}
                    for f in next((x.get("input_fastq_artifacts", []) for x in quant_samples if x.get("sample_id") == row["sample_id"]), [])
                ],
            },
            "differential_results_source": {
                "quantification_method": "Salmon",
                "quantification_version": quant_manifest.get("version"),
                "quantification_option_noLengthCorrection": quant_manifest.get("option_noLengthCorrection"),
                "reference_assembly": "GRCh38",
                "annotation_release": "Ensembl 97",
                "input_method": "Salmon quant.sf imported through tximport; separate from GEO normalized expression matrix",
                "tximport_version": tximport_version,
                "differential_method": "DESeq2",
                "differential_method_version": differential_method_version,
                "design_formula": "~ condition; independent two-level model for the specified perturbation stratum",
                "multiple_testing_method": "Benjamini-Hochberg",
                "quant_manifest_sha256": quant_manifest_sha,
            },
            "contrasts": [{"contrast_id": spec["contrast_id"], "numerator_condition": spec["numerator"],
                           "denominator_condition": spec["denominator"], "question": spec["question"]}],
            "analysis_plan_status": "predeclared",
            "analysis_plan_reference": "docs/gse134986/contrast_plan_v1.json",
            "paper_supplementary_table": spec["table"],
            "published_supplementary_source": {
                "filename": published_record["filename"],
                "sha256": published_record["sha256"],
                "size_bytes": published_record["size_bytes"],
                "url": published_record.get("url"),
            },
            "computed_differential_results_source": {
                "filename": Path(spec["computed"]).name,
                "sha256": result_source_sha256,
            },
            "model_version_ids": [],
            "evidence_claim_ids": [],
            "variable_context_codes": [],
            "interpretation_boundary": "Expression abundance and differential-expression estimates do not measure protein activity, phosphorylation, cleavage, respiration or mitophagic flux.",
            "import_gate": {
                "dataset_must_be_registered_and_approved": True,
                "dataset_source_type": "public_authorized",
                "authorization_reference_required": True,
                "license_reference_required": True,
                "MEDUSA_ALLOW_NON_SYNTHETIC_DATA_must_be_explicitly_enabled": True,
            },
        }
        metadata["bundle_artifact_hashes"] = {
            "sample_manifest.csv": file_digest(bundle_dir / "sample_manifest.csv"),
            "expression_matrix.csv": file_digest(bundle_dir / "expression_matrix.csv"),
            "differential_results.csv": file_digest(bundle_dir / "differential_results.csv"),
        }
        metadata_path = bundle_dir / "metadata.json"
        metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        bundle_path = output_root / f"{spec['slug']}.zip"
        with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for child in sorted(bundle_dir.iterdir()):
                if child.is_file():
                    archive.write(child, child.name)
        bundle_records.append({"table": spec["table"], "status": "bundle_ready", "bundle": bundle_path.name,
                               "bundle_sha256": file_digest(bundle_path), "analysis_id": metadata["analysis_id"],
                               "contrast_id": spec["contrast_id"], "differential_gene_rows": len(out_rows)})

    multi_contrast_record = None
    if args.build_multi_contrast_ri5:
        multi_contrast_record = build_multi_contrast_ri5_bundle(
            sample_manifest_out=sample_manifest_out,
            matrix_path=matrix_path,
            analysis_dir=analysis_dir,
            output_root=output_root,
            dataset_id=args.dataset_id,
            analysis_mode=args.analysis_mode,
            quant_manifest=quant_manifest,
            quant_manifest_sha=quant_manifest_sha,
            differential_method_version=differential_method_version,
            tximport_version=tximport_version,
            supplement_audit=supplement_audit,
            gene_annotation_path=gene_annotation_path,
        )

    report = {
        "study": "GSE134986",
        "analysis_mode": args.analysis_mode,
        "dataset_id_template": args.dataset_id,
        "published_supplements_status": supplement_audit["status"],
        "published_table_statuses": supplement_audit["table_statuses"],
        "bundles": bundle_records,
        "multi_contrast_ri5_bundle": multi_contrast_record,
        "submission_gate": {
            "dataset_must_exist": True,
            "dataset_source_type": "public_authorized",
            "dataset_access_status": "approved",
            "authorization_reference_required": True,
            "license_reference_required": True,
            "MEDUSA_ALLOW_NON_SYNTHETIC_DATA_must_be_explicitly_enabled": True,
        },
        "critical_source_separation": "The expression matrix is a GEO submitter-normalized matrix for descriptive/signature work. Differential results are computed separately from Salmon/tximport estimates. The bundle does not imply that the DESeq2 results were calculated from the GEO normalized matrix.",
        "limitation": "Bundles are preparation artifacts only; this script does not submit data to the live MEDUSA API or promote evidence claims.",
    }
    (output_root / "api_bundle_manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
