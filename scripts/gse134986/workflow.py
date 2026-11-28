#!/usr/bin/env python3
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from medusa.transcriptomics.gse134986.acquisition import (
    _validate_gzip, download_file, file_hashes, safe_urlopen, validate_download_url,
    validate_supplementary_csv_file,
)
from medusa.transcriptomics.gse134986.runner import executable_version, run_command
from medusa.transcriptomics.gse134986.study import (
    ENA_FILEREPORT_URL, GEO_SOFT_URL, PMC_ARTICLE_URL,
    GEO_MATRIX_1_URL, GEO_MATRIX_2_URL,
    EXPECTED_TITLES, audit_expected_samples, parse_ena_filereport,
    parse_geo_soft, reconcile_geo_ena, samples_to_csv,
)

DEFAULT_WORKDIR = Path("data/GSE134986")
ENA_FIELDS = ",".join([
    "run_accession", "experiment_accession", "sample_accession", "secondary_sample_accession",
    "sample_alias", "sample_title", "fastq_ftp", "fastq_md5", "fastq_bytes", "library_layout",
    "instrument_platform", "instrument_model", "read_count", "base_count",
])


def fetch_bytes(url: str, timeout: int = 90) -> bytes:
    req = Request(url, headers={"User-Agent": "MEDUSA-research-workflow/4.93.0-RI4", "Accept-Encoding": "identity"})
    with safe_urlopen(req, timeout=timeout) as response:
        if getattr(response, "status", 200) != 200:
            raise RuntimeError(f"Unexpected HTTP status for {url}: {response.status}")
        return response.read()


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, path)


def write_tsv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError("No rows to write")
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0])
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def directory_manifest(path: Path) -> dict:
    """Return a deterministic file inventory and digest for a generated directory."""
    if not path.is_dir():
        raise FileNotFoundError(path)
    entries = []
    for item in sorted(x for x in path.rglob("*") if x.is_file()):
        sha, md5, size = file_hashes(item)
        entries.append({"path": item.relative_to(path).as_posix(), "size_bytes": size, "sha256": sha})
    payload = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"file_count": len(entries), "total_size_bytes": sum(x["size_bytes"] for x in entries),
            "sha256": hashlib.sha256(payload).hexdigest(), "files": entries}


def command_resolve(args) -> None:
    work = Path(args.workdir).resolve()
    raw_dir = work / "metadata" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    soft_path = raw_dir / "GSE134986_family.soft.gz"
    if args.refresh or not soft_path.exists():
        result = download_file(GEO_SOFT_URL, soft_path, max_bytes=100 * 1024 * 1024)
        print(f"GEO SOFT: {result.size_bytes} bytes sha256={result.sha256}")
    soft_payload = soft_path.read_bytes()
    samples = parse_geo_soft(soft_payload)
    audit = audit_expected_samples(samples)
    write_json(work / "metadata" / "geo_sample_audit.json", audit)
    if not audit["passed"]:
        raise RuntimeError(f"GEO sample audit failed: {audit}")
    sample_manifest = samples_to_csv(samples)
    (work / "metadata" / "sample_manifest.csv").write_bytes(sample_manifest)

    params = {
        "accession": "SRP216602", "result": "read_run", "fields": ENA_FIELDS,
        "format": "tsv", "download": "true",
    }
    ena_url = ENA_FILEREPORT_URL + "?" + urlencode(params)
    ena_path = raw_dir / "SRP216602_read_run.tsv"
    ena_payload = fetch_bytes(ena_url)
    ena_path.write_bytes(ena_payload)
    runs = parse_ena_filereport(ena_payload)
    reconciled = reconcile_geo_ena(samples, runs)
    reconciled_path = work / "metadata" / "runs_manifest.tsv"
    write_tsv(reconciled_path, reconciled["runs"])
    report = {
        "study_accession": "GSE134986", "bioproject": "PRJNA557038", "sra_study": "SRP216602",
        "geo_audit": audit, "ena_run_count": len(runs), "reconciliation": {
            "mapped_sample_count": reconciled["mapped_sample_count"],
            "run_count": reconciled["run_count"], "unmatched_runs": reconciled["unmatched_runs"],
            "missing_gsm": reconciled["missing_gsm"], "passed": reconciled["passed"],
        },
        "inputs": {
            "geo_soft": {"path": str(soft_path.relative_to(work)), "sha256": hashlib.sha256(soft_payload).hexdigest()},
            "ena_filereport": {"path": str(ena_path.relative_to(work)), "sha256": hashlib.sha256(ena_payload).hexdigest()},
        },
        "limitations": [
            "GSM-to-run mapping is accepted only through explicit BioSample/experiment identifiers.",
            "A GEO sample can map to multiple sequencing runs; no assumption of one GSM = one SRR is made.",
            "Sample titles are checked against a versioned expected-sample list; detailed metadata comes from GEO SOFT.",
        ],
    }
    write_json(work / "metadata" / "reconciliation_report.json", report)
    print(json.dumps(report, indent=2))
    if not reconciled["passed"]:
        raise RuntimeError("GEO/ENA reconciliation incomplete; inspect reconciliation_report.json")


def _file_columns(value: str, label: str, expected_count: int) -> list[str]:
    parts = [x for x in (value or "").split(";") if x]
    if len(parts) != expected_count:
        raise ValueError(f"ENA {label} has {len(parts)} entries; expected {expected_count}")
    return parts


def command_download_processed(args) -> None:
    work = Path(args.workdir).resolve()
    out = work / "processed"
    out.mkdir(parents=True, exist_ok=True)
    urls = [
        ("GSE134986_XG_normalized_counts1.csv.gz", GEO_MATRIX_1_URL),
        ("GSE134986_XG_normalized_counts2.csv.gz", GEO_MATRIX_2_URL),
    ]
    rows = []
    for filename, url in urls:
        result = download_file(url, out / filename, max_bytes=50 * 1024 * 1024)
        rows.append({"filename": filename, "url": url, "size_bytes": result.size_bytes,
                     "sha256": result.sha256, "md5": result.md5})
        print(f"Downloaded {filename}: {result.size_bytes} bytes")
    write_json(out / "processed_file_manifest.json", {
        "dataset": "GSE134986", "data_level": "normalized_counts",
        "note": "GEO describes these submitted matrices as normalized counts. They must not be supplied to DESeq2 as raw counts.",
        "files": rows,
    })


def command_download_fastq(args) -> None:
    work = Path(args.workdir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    if args.limit is not None and args.limit < 1:
        raise ValueError("--limit must be >= 1")
    manifest = work / "metadata" / "runs_manifest.tsv"
    if not manifest.exists():
        raise FileNotFoundError("Run workflow resolve first")
    runs = list(csv.DictReader(manifest.open(encoding="utf-8"), delimiter="\t"))
    selected = runs if args.limit is None else runs[:args.limit]
    planned = []
    for run in selected:
        n_files = len([x for x in (run.get("fastq_ftp") or "").split(";") if x])
        if n_files == 0:
            raise ValueError(f"ENA does not provide FASTQ files for run {run.get('run_accession')}")
        files = _file_columns(run.get("fastq_ftp", ""), "fastq_ftp", n_files)
        md5s = _file_columns(run.get("fastq_md5", ""), "fastq_md5", n_files)
        sizes = _file_columns(run.get("fastq_bytes", ""), "fastq_bytes", n_files)
        for index, (remote, md5, size_text) in enumerate(zip(files, md5s, sizes), start=1):
            url = remote if remote.startswith("https://") else "https://" + remote.lstrip("/")
            validate_download_url(url)
            filename = url.rsplit("/", 1)[-1]
            if not filename or filename in {".", ".."} or Path(filename).name != filename:
                raise ValueError(f"Unsafe FASTQ filename returned by ENA: {filename!r}")
            planned.append({"gsm": run["gsm"], "run_accession": run["run_accession"], "url": url,
                            "filename": filename, "md5": md5, "size_bytes": int(size_text),
                            "layout": run["library_layout"], "file_index": index})
    filenames = [x["filename"] for x in planned]
    duplicates = sorted({name for name in filenames if filenames.count(name) > 1})
    if duplicates:
        raise ValueError(f"ENA FASTQ filename collision would overwrite files: {duplicates[:10]}")
    total_bytes = sum(x["size_bytes"] for x in planned)
    usage = shutil.disk_usage(work)
    reserve = int(args.reserve_gb * 1024**3)
    write_json(work / "raw" / "fastq_download_plan.json", {
        "study": "SRP216602", "file_count": len(planned), "total_bytes": total_bytes,
        "total_gib": round(total_bytes / 1024**3, 2),
        "disk_free_bytes_before": usage.free,
        "disk_free_gib_before": round(usage.free / 1024**3, 2),
        "reserve_bytes": reserve,
        "required_bytes": total_bytes + reserve,
        "required_gib": round((total_bytes + reserve) / 1024**3, 2),
        "files": planned,
        "download_executed": bool(args.execute),
    })
    print(f"Plan: {len(planned)} FASTQ file(s), {total_bytes:,} bytes (~{total_bytes / 1024**3:.2f} GiB); free disk {usage.free:,} bytes (~{usage.free / 1024**3:.2f} GiB).")
    if usage.free < total_bytes + reserve:
        msg = f"Insufficient disk space: need {total_bytes + reserve:,} bytes (~{(total_bytes + reserve)/1024**3:.2f} GiB) including reserve, have {usage.free:,} bytes (~{usage.free/1024**3:.2f} GiB)"
        if args.execute:
            raise RuntimeError(msg)
        else:
            print(f"AVISO: {msg}")
            print(f"Plano gravado em {work / 'raw' / 'fastq_download_plan.json'}. Libere espaço antes de executar fastq-download.")
            return
    if not args.execute:
        print("Dry-run only. Re-run with --execute to download.")
        return
    out_dir = work / "raw" / "fastq"
    out_dir.mkdir(parents=True, exist_ok=True)

    def _download_one(pair: tuple[int, dict]) -> None:
        index, item = pair
        dest = out_dir / item["filename"]
        if dest.is_file() and dest.stat().st_size == item["size_bytes"]:
            try:
                _validate_gzip(dest)
                sha, md5, size = file_hashes(dest)
                if md5.lower() == item["md5"].lower():
                    item["downloaded_sha256"] = sha
                    item["downloaded_size_bytes"] = size
                    print(f"[{index}/{len(planned)}] already verified {item['filename']}", flush=True)
                    return
            except (OSError, ValueError):
                pass
        result = download_file(
            item["url"],
            dest,
            expected_md5=item["md5"],
            expected_size=item["size_bytes"],
            max_bytes=args.max_file_gb * 1024**3,
            retries=args.retries,
            timeout=120,
        )
        item["downloaded_sha256"] = result.sha256
        item["downloaded_size_bytes"] = result.size_bytes
        print(f"[{index}/{len(planned)}] verified {item['filename']}", flush=True)

    workers = max(1, min(args.workers, 4))
    indexed = list(enumerate(planned, start=1))
    if workers == 1:
        for pair in indexed:
            _download_one(pair)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(_download_one, indexed))
    write_json(work / "raw" / "fastq_download_manifest.json", {
        "study": "SRP216602", "file_count": len(planned), "total_bytes": total_bytes, "files": planned,
    })


def command_qc(args) -> None:
    work = Path(args.workdir).resolve()
    manifest_path = work / "raw" / "fastq_download_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError("FASTQ manifest is missing; execute download-fastq first")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fastq_paths = [work / "raw" / "fastq" / x["filename"] for x in manifest["files"]]
    missing = [str(x) for x in fastq_paths if not x.is_file()]
    if missing:
        raise FileNotFoundError(f"FASTQ files are missing: {missing[:5]}")
    qc_dir = work / "qc" / "fastqc"
    qc_dir.mkdir(parents=True, exist_ok=True)
    fastqc = executable_version("fastqc", ("--version",))
    if not fastqc.get("available"):
        raise RuntimeError("FastQC is required for this command but was not found in PATH")
    cmd = ["fastqc", "--threads", str(args.threads), "--outdir", str(qc_dir), *map(str, fastq_paths)]
    run_command(cmd, cwd=work, log_path=work / "logs" / "fastqc.json", timeout=args.timeout)
    multiqc = executable_version("multiqc", ("--version",))
    if multiqc.get("available"):
        run_command(["multiqc", str(qc_dir), "--outdir", str(work / "qc" / "multiqc"), "--force"],
                    cwd=work, log_path=work / "logs" / "multiqc.json", timeout=args.timeout)
    else:
        print("MultiQC not found; FastQC completed, MultiQC summary skipped.")
    write_json(work / "qc" / "tool_versions.json", {"fastqc": fastqc, "multiqc": multiqc})


def command_prepare_reference(args) -> None:
    work = Path(args.workdir).resolve()
    refdir = work / "reference" / "ensembl_97"
    refdir.mkdir(parents=True, exist_ok=True)
    files = [
        ("Homo_sapiens.GRCh38.cdna.all.fa.gz", "https://ftp.ensembl.org/pub/release-97/fasta/homo_sapiens/cdna/Homo_sapiens.GRCh38.cdna.all.fa.gz"),
        ("Homo_sapiens.GRCh38.97.gtf.gz", "https://ftp.ensembl.org/pub/release-97/gtf/homo_sapiens/Homo_sapiens.GRCh38.97.gtf.gz"),
    ]
    results = []
    for filename, url in files:
        result = download_file(url, refdir / filename, max_bytes=5 * 1024**3)
        results.append({"filename": filename, "url": url, "size_bytes": result.size_bytes,
                        "sha256": result.sha256, "md5": result.md5})
        print(f"Reference verified: {filename}")
    write_json(refdir / "reference_manifest.json", {
        "organism": "Homo sapiens", "assembly": "GRCh38", "annotation_release": "Ensembl 97",
        "files": results, "historical_protocol_reference": True,
    })
    run_command([sys.executable, str(ROOT / "scripts/gse134986/build_tx2gene.py"),
                 "--gtf", str(refdir / files[1][0]), "--out", str(refdir / "tx2gene.tsv"),
                 "--gene-annotation-out", str(refdir / "gene_annotation.tsv")],
                cwd=ROOT, log_path=work / "logs" / "build_tx2gene.json", timeout=3600)
    generated = []
    for name in ("tx2gene.tsv", "gene_annotation.tsv"):
        sha, md5, size = file_hashes(refdir / name)
        generated.append({"filename": name, "sha256": sha, "md5": md5, "size_bytes": size})
    ref_manifest_path = refdir / "reference_manifest.json"
    ref_manifest = json.loads(ref_manifest_path.read_text(encoding="utf-8")) if ref_manifest_path.exists() else {}
    ref_manifest["generated_products"] = generated
    ref_manifest["tx2gene_policy"] = {
        "transcript_version_suffix": "preserved_to_match_Salmon_quant_sf_Name",
        "gene_version_suffix": "removed_to_stabilize_Ensembl_gene_id",
    }
    write_json(refdir / "reference_manifest.json", ref_manifest)


def command_salmon_index(args) -> None:
    work = Path(args.workdir).resolve()
    refdir = work / "reference" / "ensembl_97"
    fasta = refdir / "Homo_sapiens.GRCh38.cdna.all.fa.gz"
    index = refdir / "salmon_index"
    if not fasta.exists():
        raise FileNotFoundError("Ensembl 97 cDNA FASTA missing; run prepare-reference")
    report = executable_version("salmon", ("--version",))
    if not report.get("available"):
        raise RuntimeError("Salmon not found in PATH")
    if args.historical_strict and "0.14.1" not in (report.get("stdout", "") + report.get("stderr", "")):
        raise RuntimeError("Historical strict mode requires Salmon 0.14.1")
    fasta_sha, fasta_md5, fasta_size = file_hashes(fasta)
    reference_manifest = json.loads((refdir / "reference_manifest.json").read_text(encoding="utf-8"))
    run_info = run_command(["salmon", "index", "-t", str(fasta), "-i", str(index), "-k", str(args.kmer)],
                           cwd=work, log_path=work / "logs" / "salmon_index.json", timeout=args.timeout)
    index_inventory = directory_manifest(index)
    write_json(refdir / "salmon_index_version.json", {
        "salmon": report, "index_kmer": args.kmer, "transcriptome_fasta_sha256": fasta_sha,
        "reference_manifest_sha256": hashlib.sha256(json.dumps(reference_manifest, sort_keys=True).encode()).hexdigest(),
        "index_inventory": index_inventory, "index_command_log_sha256": run_info["log_sha256"],
    })


def validate_run_fastq_layout(layout: str, filenames: list[str], run_accession: str) -> None:
    """Fail closed if ENA file names do not establish the expected read-mate order."""
    mate_pattern = re.compile(r"(?:_|-)(?:R)?([12])(?=_|\.|$)", re.I)
    if layout == "PAIRED":
        if not filenames or len(filenames) % 2:
            raise RuntimeError(f"Paired run {run_accession} must contain an even, non-zero number of FASTQ files")
        for left, right in zip(filenames[0::2], filenames[1::2]):
            left_mate = mate_pattern.search(left)
            right_mate = mate_pattern.search(right)
            if not left_mate or not right_mate:
                raise RuntimeError(f"Cannot identify R1/R2 mate markers for paired run {run_accession}: {left}, {right}")
            if (left_mate.group(1), right_mate.group(1)) != ("1", "2"):
                raise RuntimeError(f"Paired FASTQ mate order is invalid for {run_accession}: {left}, {right}")
    elif layout == "SINGLE":
        if any(mate_pattern.search(name) and mate_pattern.search(name).group(1) == "2" for name in filenames):
            raise RuntimeError(f"Single-end run {run_accession} unexpectedly contains an R2 FASTQ")
    else:
        raise RuntimeError(f"Unsupported library layout for {run_accession}: {layout}")


def build_salmon_quant_command(layout: str, fastq_paths: list[str], index: Path,
                               library_type: str, threads: int, output_dir: Path) -> list[str]:
    """Build a Salmon argv vector; multiple read files are separate argv items."""
    if not fastq_paths:
        raise ValueError("At least one FASTQ path is required")
    common = ["salmon", "quant", "-i", str(index), "-l", library_type, "--noLengthCorrection"]
    if layout == "SINGLE":
        read_args = ["-r", *fastq_paths]
    elif layout == "PAIRED":
        if len(fastq_paths) % 2:
            raise ValueError(f"Paired-end FASTQ count must be even, got {len(fastq_paths)}")
        mates1 = fastq_paths[0::2]
        mates2 = fastq_paths[1::2]
        read_args = ["-1", *mates1, "-2", *mates2]
    else:
        raise ValueError(f"Unsupported library layout: {layout}")
    return [*common, *read_args, "-p", str(threads), "-o", str(output_dir)]


def command_salmon_quant(args) -> None:
    work = Path(args.workdir).resolve()
    manifest_path = work / "metadata" / "runs_manifest.tsv"
    fastq_manifest_path = work / "raw" / "fastq_download_manifest.json"
    if not manifest_path.exists() or not fastq_manifest_path.exists():
        raise FileNotFoundError("Resolve and download FASTQ before quantification")
    index_manifest = work/"reference"/"ensembl_97"/"salmon_index_version.json"
    if not index_manifest.is_file():
        raise FileNotFoundError("Salmon index manifest missing; run salmon-index first")
    runs = list(csv.DictReader(manifest_path.open(encoding="utf-8"), delimiter="\t"))
    fmanifest = json.loads(fastq_manifest_path.read_text(encoding="utf-8"))
    files_by_run = {}
    for item in fmanifest["files"]:
        file_path = work / "raw" / "fastq" / item["filename"]
        if not file_path.is_file():
            raise FileNotFoundError(f"Downloaded FASTQ is missing: {file_path}")
        sha, md5, size = file_hashes(file_path)
        if size != int(item["size_bytes"]) or md5.lower() != item["md5"].lower():
            raise ValueError(f"FASTQ integrity metadata mismatch: {file_path.name}")
        if item.get("downloaded_sha256") and sha != item["downloaded_sha256"]:
            raise ValueError(f"FASTQ SHA-256 differs from download manifest: {file_path.name}")
        files_by_run.setdefault(item["run_accession"], []).append({**item, "path": str(file_path)})
    expected_runs = {row["run_accession"] for row in runs}
    observed_runs = set(files_by_run)
    if expected_runs != observed_runs:
        raise RuntimeError(f"FASTQ run coverage incomplete: missing={sorted(expected_runs-observed_runs)}, unexpected={sorted(observed_runs-expected_runs)}")
    by_gsm = {}
    for run in runs:
        run_files = sorted(files_by_run.get(run["run_accession"], []), key=lambda x: int(x.get("file_index", 0)))
        layout = run["library_layout"]
        validate_run_fastq_layout(layout, [x["filename"] for x in run_files], run["run_accession"])
        by_gsm.setdefault(run["gsm"], []).extend(x["path"] for x in run_files)
    index = work / "reference" / "ensembl_97" / "salmon_index"
    report = executable_version("salmon", ("--version",))
    version_text = report.get("stdout", "") + report.get("stderr", "")
    if not report.get("available"):
        raise RuntimeError("Salmon not found")
    if args.historical_strict and "0.14.1" not in version_text:
        raise RuntimeError("Historical strict mode requires Salmon 0.14.1")
    index_version = json.loads(index_manifest.read_text(encoding="utf-8"))
    index_version_text = json.dumps(index_version.get("salmon", {}), sort_keys=True)
    if index_version_text and version_text.strip() not in index_version_text:
        raise RuntimeError("Salmon executable version differs from the version used to build the index")
    reference_manifest_path = work / "reference" / "ensembl_97" / "reference_manifest.json"
    reference_manifest = json.loads(reference_manifest_path.read_text(encoding="utf-8"))
    current_reference_digest = hashlib.sha256(json.dumps(reference_manifest, sort_keys=True).encode()).hexdigest()
    if current_reference_digest != index_version.get("reference_manifest_sha256"):
        raise RuntimeError("Reference manifest changed after Salmon index construction; rebuild the index")
    fasta_path = work / "reference" / "ensembl_97" / "Homo_sapiens.GRCh38.cdna.all.fa.gz"
    if file_hashes(fasta_path)[0] != index_version.get("transcriptome_fasta_sha256"):
        raise RuntimeError("Transcriptome FASTA hash differs from the FASTA used for the Salmon index")
    actual_index_inventory = directory_manifest(index)
    if actual_index_inventory.get("sha256") != index_version.get("index_inventory", {}).get("sha256"):
        raise RuntimeError("Salmon index files changed after index creation")
    out_root = work / "quant" / "salmon"
    out_root.mkdir(parents=True, exist_ok=True)
    # Aggregate all runs belonging to the same GSM while preserving reported layout.
    layout_by_gsm = {}
    for run in runs:
        layout = run["library_layout"]
        old = layout_by_gsm.setdefault(run["gsm"], layout)
        if old != layout:
            raise RuntimeError(f"Mixed library layouts for {run['gsm']}; resolve before quantification")
    quant_records = []
    sample_manifest = list(csv.DictReader((work / "metadata" / "sample_manifest.csv").open(encoding="utf-8")))
    if len(sample_manifest) != len(EXPECTED_TITLES) or {x["sample_id"] for x in sample_manifest} != set(EXPECTED_TITLES):
        raise RuntimeError("Sample manifest does not contain the exact 28 expected GSM records")
    for sample in sample_manifest:
        gsm = sample["sample_id"]
        fq = by_gsm.get(gsm, [])
        if not fq:
            raise RuntimeError(f"No downloaded FASTQ files mapped to {gsm}")
        layout = layout_by_gsm.get(gsm)
        qdir = out_root / gsm
        try:
            cmd = build_salmon_quant_command(layout, fq, index, args.library_type, args.threads, qdir)
        except ValueError as exc:
            raise RuntimeError(f"Unable to build Salmon command for {gsm}: {exc}") from exc
        run_command(cmd, cwd=work, log_path=work / "logs" / f"salmon_quant_{gsm}.json", timeout=args.timeout)
        quant_sf = qdir / "quant.sf"
        if not quant_sf.is_file() or quant_sf.stat().st_size == 0:
            raise RuntimeError(f"Salmon did not produce a non-empty quant.sf for {gsm}")
        quant_sha, quant_md5, quant_size = file_hashes(quant_sf)
        input_artifacts = []
        for input_path in fq:
            input_sha, input_md5, input_size = file_hashes(Path(input_path))
            input_artifacts.append({"path": input_path, "sha256": input_sha, "md5": input_md5, "size_bytes": input_size})
        quant_records.append({"sample_id": gsm, "library_layout": layout, "quant_sf": str(quant_sf),
                              "quant_sf_sha256": quant_sha, "quant_sf_md5": quant_md5, "quant_sf_size_bytes": quant_size,
                              "input_fastq": fq, "input_fastq_artifacts": input_artifacts,
                              "library_type_argument": args.library_type,
                              "no_length_correction": True, "salmon_version": version_text.strip(),
                              "command": cmd})
        print(f"Salmon quantification completed: {gsm}")
    write_json(work / "quant" / "salmon" / "quant_manifest.json", {
        "study": "GSE134986", "quantifier": "Salmon", "version": version_text.strip(),
        "option_noLengthCorrection": True, "library_type_argument": args.library_type,
        "salmon_index_digest": index_version.get("index_inventory", {}).get("sha256"),
        "reference_manifest_digest": index_version.get("reference_manifest_sha256"),
        "run_count": len(expected_runs), "run_accessions": sorted(expected_runs),
        "library_type_note": "-l A is Salmon's automatic library-type detection; this is an operational declaration and must be recorded, not assumed to match the historical command unless original command logs confirm it.",
        "samples": quant_records,
    })


SUPPLEMENT_TABLES = (
    "1556365_SuppTable1.csv",
    "1556365_SuppTable2.csv",
    "1556365_SuppTable5.csv",
    "1556365_SuppTable6.csv",
    "1556365_SuppTable7.csv",
)
PMC_SUPP_BASE_URL = "https://pmc.ncbi.nlm.nih.gov/articles/instance/7147832/bin/NIHMS1556365-supplement-"


def command_download_supplements(args) -> None:
    work = Path(args.workdir).resolve()
    out = work / "published_reference"
    out.mkdir(parents=True, exist_ok=True)
    html = fetch_bytes(PMC_ARTICLE_URL).decode("utf-8", errors="replace")
    from html.parser import HTMLParser
    from urllib.parse import urljoin
    targets = set(SUPPLEMENT_TABLES)
    class LinkParser(HTMLParser):
        def __init__(self):
            super().__init__(); self.links=[]
        def handle_starttag(self, tag, attrs):
            if tag.lower() == "a":
                d=dict(attrs); href=d.get("href", "")
                if any(name in href for name in targets): self.links.append(urljoin(PMC_ARTICLE_URL, href))
    parser = LinkParser(); parser.feed(html)
    found = {}
    for url in parser.links:
        basename = url.rsplit("/",1)[-1].split("?",1)[0]
        for canonical_name in targets:
            if canonical_name in basename:
                found[canonical_name] = url
    missing = sorted(targets - set(found))
    if missing:
        raise RuntimeError(f"Unable to discover PMC supplementary links: {missing}; inspect {PMC_ARTICLE_URL}")
    results=[]
    for name,url in sorted(found.items()):
        tmp_target = out / f".tmp_{name}"
        try:
            res = download_file(url, tmp_target, max_bytes=50 * 1024 * 1024)
            validate_supplementary_csv_file(tmp_target)
            os.replace(tmp_target, out / name)
        except Exception:
            tmp_target.unlink(missing_ok=True)
            raise
        results.append({"filename":name,"url":url,"size_bytes":res.size_bytes,"sha256":res.sha256})
        print(f"Supplementary table verified: {name}")
    write_json(out/"supplementary_manifest.json", {"article":"Guo et al. Nature 2020","pmcid":"PMC7147832","files":results})


def _resolve_supplement_candidate(source_dir: Path, canonical_name: str) -> Path | None:
    for candidate in (source_dir / canonical_name, source_dir / f"NIHMS1556365-supplement-{canonical_name}"):
        if candidate.is_file():
            return candidate
    return None


def command_import_supplements(args) -> None:
    """Validate manually browser-downloaded PMC supplementary CSVs, seal manifest, and run compare-supplements."""
    work = Path(args.workdir).resolve()
    source_dir = Path(args.source_dir).expanduser().resolve()
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Supplementary source directory does not exist: {source_dir}")

    out = work / "published_reference"
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "supplementary_manifest.json"
    existing_urls: dict[str, str] = {}
    if manifest_path.is_file():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in existing.get("files", []):
            if entry.get("filename") and entry.get("url"):
                existing_urls[entry["filename"]] = entry["url"]

    resolved: dict[str, Path] = {}
    missing: list[str] = []
    for name in SUPPLEMENT_TABLES:
        candidate = _resolve_supplement_candidate(source_dir, name)
        if candidate is None:
            missing.append(name)
        else:
            resolved[name] = candidate
    if missing:
        raise FileNotFoundError(
            f"Missing required GSE134986 supplementary CSV file(s) in {source_dir}: {missing}"
        )

    # Fail closed before overwriting any destination file: every input must pass CSV/PoW validation.
    for name in SUPPLEMENT_TABLES:
        validate_supplementary_csv_file(resolved[name])

    results = []
    for name in SUPPLEMENT_TABLES:
        src_path = resolved[name]
        dest_path = out / name
        tmp_target = out / f".tmp_{name}"
        try:
            shutil.copyfile(src_path, tmp_target)
            validate_supplementary_csv_file(tmp_target)
            os.replace(tmp_target, dest_path)
        except Exception:
            tmp_target.unlink(missing_ok=True)
            raise
        sha, md5, size = file_hashes(dest_path)
        results.append(
            {
                "filename": name,
                "url": existing_urls.get(name, f"{PMC_SUPP_BASE_URL}{name}"),
                "size_bytes": size,
                "sha256": sha,
                "md5": md5,
            }
        )
        print(f"Imported & verified supplementary CSV: {name} (sha256={sha})")

    manifest_payload = {
        "article": "Guo et al. Nature 2020",
        "pmcid": "PMC7147832",
        "source": "manual_browser_import",
        "files": results,
    }
    write_json(manifest_path, manifest_payload)
    write_json(
        work / "logs" / "import_supplements.json",
        {"status": "imported", "source_dir": str(source_dir), "files": results},
    )

    if not args.skip_compare:
        compared_modes = []
        for mode in args.modes:
            if not (work / "analysis" / mode).is_dir():
                continue
            cmp_args = argparse.Namespace(workdir=str(work), analysis_mode=mode)
            command_compare_supplements(cmp_args)
            compared_modes.append(mode)
        print(f"Completed supplementary comparison for modes: {compared_modes}")


def command_combine_processed(args) -> None:
    work=Path(args.workdir).resolve()
    manifest=work/"metadata"/"sample_manifest.csv"
    matrix1=work/"processed"/"GSE134986_XG_normalized_counts1.csv.gz"
    matrix2=work/"processed"/"GSE134986_XG_normalized_counts2.csv.gz"
    for path in (manifest,matrix1,matrix2):
        if not path.is_file(): raise FileNotFoundError(f"Missing required input: {path}")
    out=work/"processed"/"combined_normalized_counts.csv"
    annotation = work/"reference"/"ensembl_97"/"gene_annotation.tsv"
    log2_out = work/"processed"/"combined_log2_normalized_expression.csv"
    command = [sys.executable,str(ROOT/"scripts/gse134986/combine_processed_matrices.py"),
               "--sample-manifest",str(manifest),"--matrix1",str(matrix1),"--matrix2",str(matrix2),"--out",str(out),
               "--log2-out",str(log2_out)]
    if not annotation.is_file():
        raise FileNotFoundError("Ensembl 97 gene_annotation.tsv missing; run prepare-reference before combine-processed")
    command.extend(["--gene-annotation",str(annotation)])
    run_command(command,
                cwd=work,log_path=work/"logs"/"combine_processed_matrices.json",timeout=3600)
    sha,md5,size=file_hashes(out)
    log_sha,log_md5,log_size=file_hashes(log2_out)
    write_json(work/"processed"/"combined_matrix_manifest.json",{
        "dataset":"GSE134986","normalized_matrix":{"filename":out.name,"data_level":"normalized_counts",
            "size_bytes":size,"sha256":sha,"md5":md5},
        "log2_matrix":{"filename":log2_out.name,"data_level":"log2_normalized",
            "transformation":"log2(x+1)","size_bytes":log_size,"sha256":log_sha,"md5":log_md5},
        "gene_annotation_source":"GRCh38 Ensembl 97 GTF gene_annotation.tsv",
        "allowed_use":["descriptive_qc","exploratory_expression_signature_scoring"],
        "prohibited_use":["DESeq2_raw_count_input","raw_count_model_fitting","automatic_MQC_parameter_calibration"],
    })


def command_compare_supplements(args) -> None:
    work=Path(args.workdir).resolve()
    calc=work/"analysis"/args.analysis_mode
    report_name = "comparison_report.json" if args.analysis_mode == "historical-strict" else "comparison_report_modern.json"
    log_name = "compare_published_tables.json" if args.analysis_mode == "historical-strict" else "compare_published_tables_modern.json"
    run_command([sys.executable,str(ROOT/"scripts/gse134986/compare_supplementary.py"),
                 "--published-dir",str(work/"published_reference"),"--computed-dir",str(calc),
                 "--out",str(work/"published_reference"/report_name)],
                cwd=work,log_path=work/"logs"/log_name,timeout=3600)


def _run_bundle_builder(args, *, force_multi_contrast: bool = False, log_name: str = "build_api_bundles.json") -> None:
    work = Path(args.workdir).resolve()
    cmd = [
        sys.executable,
        str(ROOT / "scripts/gse134986/build_api_bundles.py"),
        "--sample-manifest", str(work / "metadata" / "sample_manifest.csv"),
        "--log2-matrix", str(work / "processed" / "combined_log2_normalized_expression.csv"),
        "--analysis-dir", str(work / "analysis" / args.analysis_mode),
        "--quant-manifest", str(work / "quant" / "salmon" / "quant_manifest.json"),
        "--matrix-manifest", str(work / "processed" / "combined_matrix_manifest.json"),
        "--supplementary-manifest", str(work / "published_reference" / "supplementary_manifest.json"),
        "--analysis-mode", args.analysis_mode,
        "--outdir", str(work / "api_bundles"),
    ]
    if getattr(args, "dataset_id", None):
        cmd.extend(["--dataset-id", args.dataset_id])
    if getattr(args, "allow_pending_supplements", False):
        cmd.append("--allow-pending-supplements")
    if force_multi_contrast or getattr(args, "build_multi_contrast_ri5", False):
        cmd.append("--build-multi-contrast-ri5")
    run_command(cmd, cwd=work, log_path=work / "logs" / log_name, timeout=3600)


def command_build_api_bundles(args) -> None:
    _run_bundle_builder(args, force_multi_contrast=False, log_name="build_api_bundles.json")


def command_build_ri5_bundle(args) -> None:
    _run_bundle_builder(args, force_multi_contrast=True, log_name="build_ri5_bundle.json")


def command_ingest_empirical_audit(args) -> None:
    work = Path(args.workdir).resolve()
    cmd = [
        sys.executable,
        str(ROOT / "scripts/gse134986/ingest_empirical_audit.py"),
        "--workdir", str(work),
        "--fdr", str(args.fdr),
    ]
    if args.bundle_zip:
        cmd.extend(["--bundle-zip", str(Path(args.bundle_zip).resolve())])
    if args.output_dir:
        cmd.extend(["--output-dir", str(Path(args.output_dir).resolve())])
    if args.report:
        cmd.extend(["--report", str(Path(args.report).resolve())])
    if args.no_reset:
        cmd.append("--no-reset")
    run_command(cmd, cwd=ROOT, log_path=work / "logs" / "ingest_empirical_audit.json", timeout=3600)

def command_run_deseq2(args) -> None:
    work = Path(args.workdir).resolve()
    rscript = executable_version("Rscript", ("--version",))
    if not rscript.get("available"):
        raise RuntimeError("Rscript is not available; install R before running DESeq2")
    required = [work/"metadata"/"sample_manifest.csv",
                work/"quant"/"salmon"/"quant_manifest.json",
                work/"reference"/"ensembl_97"/"tx2gene.tsv",
                work/"reference"/"ensembl_97"/"reference_manifest.json"]
    missing = [str(x) for x in required if not x.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing required RNA-seq analysis inputs: {missing}")
    quant_manifest = json.loads(required[1].read_text(encoding="utf-8"))
    quant_samples = quant_manifest.get("samples", [])
    if len(quant_samples) != 28 or {x.get("sample_id") for x in quant_samples} != set(EXPECTED_TITLES):
        raise RuntimeError("DESeq2 requires exactly the 28 expected, uniquely identified Salmon samples")
    for sample in quant_samples:
        quant_path = Path(sample.get("quant_sf", ""))
        if not quant_path.is_file():
            raise FileNotFoundError(f"Missing quant.sf for {sample.get('sample_id')}: {quant_path}")
        if file_hashes(quant_path)[0] != sample.get("quant_sf_sha256"):
            raise RuntimeError(f"quant.sf hash mismatch for {sample.get('sample_id')}")
        inputs = sample.get("input_fastq_artifacts", [])
        if not inputs:
            raise RuntimeError(f"Missing FASTQ provenance for {sample.get('sample_id')}")
        for artifact in inputs:
            fastq_path = Path(artifact.get("path", ""))
            if not fastq_path.is_file() or file_hashes(fastq_path)[0] != artifact.get("sha256"):
                raise RuntimeError(f"FASTQ input hash mismatch for {sample.get('sample_id')}: {fastq_path}")
    reference_manifest = json.loads(required[3].read_text(encoding="utf-8"))
    for product in reference_manifest.get("generated_products", []):
        product_path = required[3].parent / product.get("filename", "")
        if not product_path.is_file() or file_hashes(product_path)[0] != product.get("sha256"):
            raise RuntimeError(f"Reference mapping missing or hash mismatch: {product_path}")
    if args.mode == "historical-strict":
        if "0.14.1" not in str(quant_manifest.get("version", "")):
            raise RuntimeError("Historical-strict DESeq2 requires quantification produced by Salmon 0.14.1")
        if quant_manifest.get("option_noLengthCorrection") is not True:
            raise RuntimeError("Historical-strict DESeq2 requires Salmon --noLengthCorrection")
        ref_manifest = json.loads(required[3].read_text(encoding="utf-8"))
        if ref_manifest.get("annotation_release") != "Ensembl 97" or ref_manifest.get("assembly") != "GRCh38":
            raise RuntimeError("Historical-strict DESeq2 requires GRCh38 Ensembl 97 reference")
    script = ROOT/"scripts"/"gse134986"/"run_deseq2.R"
    cmd = ["Rscript", str(script), "--workdir", str(work), "--mode", args.mode]
    report = run_command(cmd, cwd=ROOT, log_path=work/"logs"/f"deseq2_{args.mode}.json", timeout=args.timeout)
    write_json(work/"analysis"/args.mode/"runner_environment.json", {
        "Rscript": rscript, "workflow_mode": args.mode,
        "command_log_sha256": report["log_sha256"],
        "strict_reproduction": args.mode == "historical-strict",
    })


def command_tool_audit(args) -> None:
    tools = {
        "salmon": executable_version("salmon", ("--version",)),
        "fastqc": executable_version("fastqc", ("--version",)),
        "multiqc": executable_version("multiqc", ("--version",)),
        "Rscript": executable_version("Rscript", ("--version",)),
        "fasterq-dump": executable_version("fasterq-dump", ("--version",)),
    }
    work=Path(args.workdir).resolve(); (work/"logs").mkdir(parents=True,exist_ok=True)
    write_json(work/"logs"/"external_tool_audit.json",tools)
    print(json.dumps(tools,indent=2))


def command_dossier(args) -> None:
    work = Path(args.workdir).resolve()
    def read_json(path):
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    def verify_file(path: Path, expected_sha: str | None) -> bool:
        return bool(expected_sha and path.is_file() and file_hashes(path)[0] == expected_sha)

    expected_files = [
        work/"metadata"/"sample_manifest.csv", work/"metadata"/"runs_manifest.tsv",
        work/"metadata"/"reconciliation_report.json", work/"processed"/"processed_file_manifest.json",
        work/"processed"/"combined_matrix_manifest.json", work/"published_reference"/"supplementary_manifest.json",
        work/"reference"/"ensembl_97"/"reference_manifest.json",
        work/"reference"/"ensembl_97"/"salmon_index_version.json",
        work/"quant"/"salmon"/"quant_manifest.json",
        work/"analysis"/"historical-strict"/"software_versions.csv",
        work/"analysis"/"historical-strict"/"replication_run_summary.csv",
        work/"published_reference"/"comparison_report.json",
        work/"api_bundles"/"api_bundle_manifest.json",
        work/"reports"/"empirical_ri6_audit_summary.json",
        work/"reports"/"empirical_ri7_concordance_and_identifiability.json",
        work/"reports"/"empirical_ri8_pathway_core_and_practical_identifiability.json",
        work/"reports"/"empirical_ri9_specificity_and_design.json",
        work/"reports"/"ri9_specificity_panels.gmt",
        work/"reports"/"empirical_ri10_basal_epistasis_and_budget.json",
        work/"reports"/"ri10_basal_stress_panels.gmt",
        work/"reports"/"empirical_ri11_heteroscedasticity_and_model_selection.json",
        work/"reports"/"ri11_scaling_panels.gmt",
        work/"reports"/"empirical_ri12_heteroscedasticity_and_washout.json",
        work/"reports"/"ri12_orthogonal_strata_panels.gmt",
        work/"reports"/"empirical_ri13_correlated_eiv_and_gls_washout.json",
        work/"reports"/"ri13_orthogonal_strata_panels.gmt",
        work/"reports"/"empirical_ri14_bifurcation_and_robust_gls.json",
        work/"reports"/"ri14_orthogonal_strata_panels.gmt",
        work/"reports"/"empirical_ri15_vif_and_mc_verification.json",
        work/"reports"/"ri15_orthogonal_strata_panels.gmt",
    ]
    artifacts=[]
    for path in expected_files:
        if path.is_file():
            sha,md5,size=file_hashes(path)
            artifacts.append({"path":str(path.relative_to(work)),"size_bytes":size,"sha256":sha})
    reconciliation = read_json(work/"metadata"/"reconciliation_report.json")
    processed = read_json(work/"processed"/"processed_file_manifest.json")
    combined = read_json(work/"processed"/"combined_matrix_manifest.json")
    quant = read_json(work/"quant"/"salmon"/"quant_manifest.json")
    table_compare = read_json(work/"published_reference"/"comparison_report.json")
    processed_files = processed.get("files", []) if processed else []
    processed_files_valid = bool(processed_files) and len(processed_files) == 2 and all(
        verify_file(work/"processed"/item.get("filename", "__missing__"), item.get("sha256"))
        for item in processed_files
    )
    normalized_meta = (combined or {}).get("normalized_matrix", {})
    log2_meta = (combined or {}).get("log2_matrix", {})
    combined_path = work/"processed"/normalized_meta.get("filename", "combined_normalized_counts.csv")
    log2_path = work/"processed"/log2_meta.get("filename", "combined_log2_normalized_expression.csv")
    combined_valid = bool(combined and verify_file(combined_path, normalized_meta.get("sha256"))
                          and verify_file(log2_path, log2_meta.get("sha256")))

    refdir = work/"reference"/"ensembl_97"
    reference_manifest = read_json(refdir/"reference_manifest.json")
    reference_files = reference_manifest.get("files", []) if reference_manifest else []
    generated_files = reference_manifest.get("generated_products", []) if reference_manifest else []
    reference_valid = bool(reference_files) and bool(generated_files) and all(
        verify_file(refdir/item.get("filename", "__missing__"), item.get("sha256"))
        for item in [*reference_files, *generated_files]
    )
    index_manifest = read_json(refdir/"salmon_index_version.json")
    index_dir = refdir/"salmon_index"
    index_valid = bool(index_manifest and index_dir.is_dir())
    if index_valid:
        index_valid = directory_manifest(index_dir).get("sha256") == index_manifest.get("index_inventory", {}).get("sha256")

    quant_samples = quant.get("samples", []) if quant else []
    quant_ids = {x.get("sample_id") for x in quant_samples}
    quant_valid = bool(quant and len(quant_samples) == 28 and quant_ids == set(EXPECTED_TITLES))
    if quant_valid:
        quant_valid = all(
            verify_file(Path(x.get("quant_sf", "")), x.get("quant_sf_sha256"))
            and Path(x.get("quant_sf", "")).stat().st_size == int(x.get("quant_sf_size_bytes", -1))
            and bool(x.get("input_fastq_artifacts"))
            and all(verify_file(Path(f.get("path", "")), f.get("sha256"))
                    and Path(f.get("path", "")).stat().st_size == int(f.get("size_bytes", -1))
                    for f in x.get("input_fastq_artifacts", []))
            for x in quant_samples
        )

    def valid_supplementary_csv(path: Path) -> bool:
        try:
            validate_supplementary_csv_file(path)
            return True
        except (OSError, ValueError, csv.Error):
            return False

    supplementary = read_json(work/"published_reference"/"supplementary_manifest.json")
    supplementary_files = supplementary.get("files", []) if supplementary else []
    supplementary_valid = len(supplementary_files) == 5 and all(
        verify_file(work/"published_reference"/x.get("filename", "__missing__"), x.get("sha256"))
        and valid_supplementary_csv(work/"published_reference"/x.get("filename", "__missing__"))
        for x in supplementary_files
    )

    summary_path = work/"analysis"/"historical-strict"/"replication_run_summary.csv"
    versions_path = work/"analysis"/"historical-strict"/"software_versions.csv"
    expected_de_outputs = [
        "supp_table_1_dox50_vs_dox0.csv",
        "supp_table_2_control_oligomycin_vs_untreated.csv",
        "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv",
        "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv",
        "supp_table_7_hri_kd_oligomycin_vs_untreated.csv",
    ]
    deseq2_completed = False
    if summary_path.is_file() and versions_path.is_file():
        try:
            with summary_path.open(encoding="utf-8-sig", newline="") as stream:
                deseq_rows = list(csv.DictReader(stream))
            with versions_path.open(encoding="utf-8-sig", newline="") as stream:
                versions_rows = list(csv.DictReader(stream))
            outputs_exist = all((work/"analysis"/"historical-strict"/name).is_file() for name in expected_de_outputs)
            versions_ok = (len(versions_rows) == 1 and bool(versions_rows[0].get("DESeq2"))
                           and bool(versions_rows[0].get("tximport")))
            deseq2_completed = len(deseq_rows) == 5 and outputs_exist and versions_ok
        except (OSError, csv.Error):
            deseq2_completed = False

    comparison_complete = bool(table_compare and table_compare.get("all_comparisons_completed"))
    if comparison_complete:
        comparison_complete = set(table_compare.get("comparisons", {})) == {"1", "2", "5", "6", "7"} and all(
            item.get("status") == "compared" for item in table_compare.get("comparisons", {}).values()
        )

    bundle_manifest_path = work/"api_bundles"/"api_bundle_manifest.json"
    api_bundles_valid = False
    if bundle_manifest_path.is_file():
        try:
            bundle_manifest = read_json(bundle_manifest_path)
            bundle_rows = bundle_manifest.get("bundles", [])
            api_bundles_valid = len(bundle_rows) == 5 and all(x.get("status") == "bundle_ready" for x in bundle_rows)
            if api_bundles_valid:
                from zipfile import ZipFile
                for bundle_record in bundle_rows:
                    bundle_path = work/"api_bundles"/bundle_record["bundle"]
                    if not bundle_path.is_file() or file_hashes(bundle_path)[0] != bundle_record.get("bundle_sha256"):
                        api_bundles_valid = False
                        break
                    with ZipFile(bundle_path) as archive:
                        if archive.testzip() is not None:
                            api_bundles_valid = False
                            break
                        meta = json.loads(archive.read("metadata.json"))
                        for artifact_name, expected_sha in meta.get("bundle_artifact_hashes", {}).items():
                            if hashlib.sha256(archive.read(artifact_name)).hexdigest() != expected_sha:
                                api_bundles_valid = False
                                break
                    if not api_bundles_valid:
                        break
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            api_bundles_valid = False

    gates = {
        "geo_metadata_resolved": bool(reconciliation and reconciliation.get("geo_audit",{}).get("passed")),
        "geo_ena_crosswalk_complete": bool(reconciliation and reconciliation.get("reconciliation",{}).get("passed")),
        "processed_files_acquired_and_hash_verified": processed_files_valid,
        "combined_normalized_and_log2_matrices_verified": combined_valid,
        "reference_and_generated_mappings_hash_verified": reference_valid,
        "salmon_index_hash_verified": index_valid,
        "fastq_all_runs_present_and_hash_verified": quant_valid,
        "salmon_quant_completed_and_hash_verified": quant_valid,
        "supplementary_tables_acquired_and_hash_verified": supplementary_valid,
        "deseq2_analysis_completed": deseq2_completed,
        "published_tables_compared": comparison_complete,
        "api_bundles_created_and_hash_verified": api_bundles_valid,
        "model_calibration_authorized": False,
        "biological_validation_passed": False,
    }
    required_gates = [
        "geo_metadata_resolved", "geo_ena_crosswalk_complete",
        "processed_files_acquired_and_hash_verified", "combined_normalized_and_log2_matrices_verified",
        "reference_and_generated_mappings_hash_verified", "salmon_index_hash_verified",
        "fastq_all_runs_present_and_hash_verified", "salmon_quant_completed_and_hash_verified",
        "supplementary_tables_acquired_and_hash_verified", "deseq2_analysis_completed", "published_tables_compared",
    ]
    status = "research_workflow_partial" if not all(gates[k] for k in required_gates) else "reproduction_artifacts_ready_for_review"
    dossier = {
        "workflow_release":"4.93.0-RI4", "study":"GSE134986", "bioproject":"PRJNA557038", "sra_study":"SRP216602",
        "status":status, "gates":gates, "artifacts":artifacts,
        "analysis_boundary":{
            "processed_geo_matrices":"normalized counts; descriptive/signature/QC only, not DESeq2 raw-count input",
            "historical_reproduction":"requires raw reads, Ensembl 97 transcriptome, Salmon 0.14.1, tximport 1.8.0 and DESeq2 1.20.0",
            "secondary_factorial_model":"separately labeled reanalysis; not identical to the paper's five separate contrasts",
            "model_bridge":"context comparison only; transcript abundance does not measure protein activity or mitochondrial function",
        "historical_filter":"rowSums(gene-level estimated counts) > 10 is the RI4 operationalization of the paper's prose; verify against original scripts if recovered",
            "calibration":"blocked; no transcript-only calibration of MQC/mtUPR parameters",
            "clinical_use":"not authorized",
        },
        "unmet_requirements": [k for k,v in gates.items() if not v],
    }
    write_json(work/"reports"/"research_dossier.json",dossier)
    print(json.dumps(dossier,indent=2))


def command_summarize_factorial(args) -> None:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "gse134986" / "summarize_deseq2_factorial.py"),
        "--workdir", str(Path(args.workdir).resolve()),
        "--mode", args.mode,
        "--fdr", str(args.fdr),
        "--lfc", str(args.lfc),
    ]
    if args.output:
        cmd.extend(["--output", args.output])
    subprocess.run(cmd, check=True)


def command_audit_concordance(args) -> None:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "gse134986" / "audit_concordance.py"),
        "--workdir", str(Path(args.workdir).resolve()),
        "--mode", args.mode,
        "--fdr", str(args.fdr),
        "--envelope-samples", str(args.envelope_samples),
        "--relative-spread", str(args.relative_spread),
    ]
    if args.output_dir:
        cmd.extend(["--output-dir", str(Path(args.output_dir).resolve())])
    if args.report:
        cmd.extend(["--report", str(Path(args.report).resolve())])
    subprocess.run(cmd, check=True)


def command_pathway_core_audit(args) -> None:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "gse134986" / "discover_pathway_core.py"),
        "--workdir", str(Path(args.workdir).resolve()),
        "--mode", args.mode,
        "--fdr", str(args.fdr),
        "--lfc", str(args.lfc),
        "--noise-sd", str(args.noise_sd),
        "--relative-span", str(args.relative_span),
        "--grid-points", str(args.grid_points),
        "--max-nfev", str(args.max_nfev),
        "--duration", str(args.duration),
        "--dt", str(args.dt),
    ]
    if args.bundle_zip:
        cmd.extend(["--bundle-zip", str(Path(args.bundle_zip).resolve())])
    if args.output_dir:
        cmd.extend(["--output-dir", str(Path(args.output_dir).resolve())])
    if args.report:
        cmd.extend(["--report", str(Path(args.report).resolve())])
    subprocess.run(cmd, check=True)


def command_specificity_design_audit(args) -> None:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "gse134986" / "evaluate_specificity_and_design.py"),
        "--workdir", str(Path(args.workdir).resolve()),
        "--mode", args.mode,
        "--fdr", str(args.fdr),
        "--lfc", str(args.lfc),
        "--noise-sd", str(args.noise_sd),
        "--relative-span", str(args.relative_span),
        "--grid-points", str(args.grid_points),
        "--max-nfev", str(args.max_nfev),
        "--duration", str(args.duration),
        "--dt", str(args.dt),
    ]
    if args.bundle_zip:
        cmd.extend(["--bundle-zip", str(Path(args.bundle_zip).resolve())])
    if args.output_dir:
        cmd.extend(["--output-dir", str(Path(args.output_dir).resolve())])
    if args.report:
        cmd.extend(["--report", str(Path(args.report).resolve())])
    if args.gmt_out:
        cmd.extend(["--gmt-out", str(Path(args.gmt_out).resolve())])
    if args.target_parameters:
        cmd.extend(["--target-parameters", *args.target_parameters])
    if args.noise_levels:
        cmd.extend(["--noise-levels", *[str(val) for val in args.noise_levels]])
    subprocess.run(cmd, check=True)


def command_epistasis_budget_audit(args) -> None:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "gse134986" / "evaluate_basal_and_epistasis_design.py"),
        "--workdir", str(Path(args.workdir).resolve()),
        "--mode", args.mode,
        "--fdr", str(args.fdr),
        "--lfc", str(args.lfc),
        "--subthreshold-padj", str(args.subthreshold_padj),
        "--noise-sd", str(args.noise_sd),
        "--relative-span", str(args.relative_span),
        "--grid-points", str(args.grid_points),
        "--max-nfev", str(args.max_nfev),
        "--duration", str(args.duration),
        "--dt", str(args.dt),
        "--max-pair-profiles", str(args.max_pair_profiles),
    ]
    if args.bundle_zip:
        cmd.extend(["--bundle-zip", str(Path(args.bundle_zip).resolve())])
    if args.output_dir:
        cmd.extend(["--output-dir", str(Path(args.output_dir).resolve())])
    if args.report:
        cmd.extend(["--report", str(Path(args.report).resolve())])
    if args.gmt_out:
        cmd.extend(["--gmt-out", str(Path(args.gmt_out).resolve())])
    if args.target_parameters:
        cmd.extend(["--target-parameters", *args.target_parameters])
    if args.skip_k1_profiles:
        cmd.append("--skip-k1-profiles")
    subprocess.run(cmd, check=True)


def command_heteroscedasticity_hypothesis_audit(args) -> None:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "gse134986" / "evaluate_heteroscedasticity_and_model_selection.py"),
        "--workdir", str(Path(args.workdir).resolve()),
        "--mode", args.mode,
        "--fdr", str(args.fdr),
        "--lfc", str(args.lfc),
        "--min-global-mean", str(args.min_global_mean),
        "--noise-sd", str(args.noise_sd),
        "--frontier-grid-points", str(args.frontier_grid_points),
        "--frontier-max-nfev", str(args.frontier_max_nfev),
        "--hypothesis-max-nfev", str(args.hypothesis_max_nfev),
        "--duration", str(args.duration),
        "--dt", str(args.dt),
        "--mc-seeds", *[str(val) for val in args.mc_seeds],
    ]
    if args.bundle_zip:
        cmd.extend(["--bundle-zip", str(Path(args.bundle_zip).resolve())])
    if args.output_dir:
        cmd.extend(["--output-dir", str(Path(args.output_dir).resolve())])
    if args.report:
        cmd.extend(["--report", str(Path(args.report).resolve())])
    if args.gmt_out:
        cmd.extend(["--gmt-out", str(Path(args.gmt_out).resolve())])
    subprocess.run(cmd, check=True)


def command_heteroscedasticity_washout_audit(args) -> None:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "gse134986" / "evaluate_heteroscedasticity_and_washout_ri12.py"),
        "--workdir", str(Path(args.workdir).resolve()),
        "--mode", args.mode,
        "--fdr", str(args.fdr),
        "--lfc", str(args.lfc),
        "--min-global-mean", str(args.min_global_mean),
        "--extreme-deviation-log2", str(args.extreme_deviation_log2),
        "--noise-sd", str(args.noise_sd),
        "--frontier-grid-points", str(args.frontier_grid_points),
        "--frontier-max-nfev", str(args.frontier_max_nfev),
        "--hypothesis-max-nfev", str(args.hypothesis_max_nfev),
        "--dt", str(args.dt),
        "--mc-seeds", *[str(val) for val in args.mc_seeds],
    ]
    if args.bundle_zip:
        cmd.extend(["--bundle-zip", str(Path(args.bundle_zip).resolve())])
    if args.output_dir:
        cmd.extend(["--output-dir", str(Path(args.output_dir).resolve())])
    if args.report:
        cmd.extend(["--report", str(Path(args.report).resolve())])
    if args.gmt_out:
        cmd.extend(["--gmt-out", str(Path(args.gmt_out).resolve())])
    subprocess.run(cmd, check=True)


def command_correlated_gls_washout_audit(args) -> None:
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "gse134986" / "evaluate_correlated_and_gls_washout_ri13.py"),
        "--workdir", str(Path(args.workdir).resolve()),
        "--mode", args.mode,
        "--fdr", str(args.fdr),
        "--lfc", str(args.lfc),
        "--min-global-mean", str(args.min_global_mean),
        "--noise-sd", str(args.noise_sd),
        "--max-nfev", str(args.max_nfev),
        "--dt", str(args.dt),
    ]
    if args.bundle_zip:
        cmd.extend(["--bundle-zip", str(Path(args.bundle_zip).resolve())])
    if args.output_dir:
        cmd.extend(["--output-dir", str(Path(args.output_dir).resolve())])
    if args.report:
        cmd.extend(["--report", str(Path(args.report).resolve())])
    if args.gmt_out:
        cmd.extend(["--gmt-out", str(Path(args.gmt_out).resolve())])
    if args.schedule_ids:
        cmd.extend(["--schedule-ids", *args.schedule_ids])
    if args.run_deseq2_loso:
        cmd.append("--run-deseq2-loso")
    subprocess.run(cmd, check=True)


def command_residual_bifurcation_robust_gls_audit(args) -> None:
    work = Path(args.workdir).resolve()
    out_dir = Path(args.output_dir).resolve() if args.output_dir else (work / "logs" / "ri14_isolated_runtime")
    report_path = Path(args.report).resolve() if args.report else (work / "reports" / "empirical_ri14_bifurcation_and_robust_gls.json")
    gmt_path = Path(args.gmt_out).resolve() if args.gmt_out else (work / "reports" / "ri14_orthogonal_strata_panels.gmt")
    cmd = [
        sys.executable,
        str(Path(__file__).resolve().with_name("evaluate_residual_bifurcation_and_robust_gls_ri14.py")),
        "--workdir",
        str(work),
        "--mode",
        args.mode,
        "--output-dir",
        str(out_dir),
        "--report",
        str(report_path),
        "--gmt-out",
        str(gmt_path),
        "--max-nfev",
        str(args.max_nfev),
        "--dt",
        str(args.dt),
    ]
    if args.no_optimize_temporal:
        cmd.append("--no-optimize-temporal")
    if args.compact:
        cmd.append("--compact")
    subprocess.run(cmd, check=True)


def command_sample_cov_vif_mc_audit(args) -> None:
    work = Path(args.workdir).resolve()
    out_dir = Path(args.output_dir).resolve() if args.output_dir else (work / "logs" / "ri15_isolated_runtime")
    report_path = Path(args.report).resolve() if args.report else (work / "reports" / "empirical_ri15_vif_and_mc_verification.json")
    gmt_path = Path(args.gmt_out).resolve() if args.gmt_out else (work / "reports" / "ri15_orthogonal_strata_panels.gmt")
    cmd = [
        sys.executable,
        str(Path(__file__).resolve().with_name("evaluate_sample_cov_vif_and_mc_verification_ri15.py")),
        "--workdir",
        str(work),
        "--mode",
        args.mode,
        "--output-dir",
        str(out_dir),
        "--report",
        str(report_path),
        "--gmt-out",
        str(gmt_path),
        "--n-mc-replicates",
        str(args.n_mc_replicates),
        "--mc-seed",
        str(args.mc_seed),
        "--max-nfev",
        str(args.max_nfev),
        "--dt",
        str(args.dt),
    ]
    if args.compact:
        cmd.append("--compact")
    subprocess.run(cmd, check=True)


def command_compare_modes(args) -> None:
    work = Path(args.workdir).resolve()
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "gse134986" / "compare_analysis_modes.py"),
        "--workdir", str(work),
        "--baseline-mode", args.baseline_mode,
        "--comparison-mode", args.comparison_mode,
        "--fdr", str(args.fdr),
    ]
    if args.out:
        cmd.extend(["--out", str(Path(args.out).resolve())])
    run_command(cmd, cwd=work, log_path=work / "logs" / "compare_analysis_modes.json", timeout=3600)


def main():
    parser=argparse.ArgumentParser(description="MEDUSA RI4 reproducible GSE134986 workflow")
    parser.add_argument("--workdir",default=str(DEFAULT_WORKDIR))
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("resolve"); p.add_argument("--refresh",action="store_true"); p.set_defaults(func=command_resolve)
    p=sub.add_parser("download-processed"); p.set_defaults(func=command_download_processed)
    p=sub.add_parser("combine-processed"); p.set_defaults(func=command_combine_processed)
    p=sub.add_parser("download-supplements"); p.set_defaults(func=command_download_supplements)
    p=sub.add_parser("import-supplements"); p.add_argument("--source-dir",required=True); p.add_argument("--modes",nargs="+",default=["historical-strict","modern-reanalysis"],choices=["historical-strict","modern-reanalysis"]); p.add_argument("--skip-compare",action="store_true"); p.set_defaults(func=command_import_supplements)
    p=sub.add_parser("compare-supplements"); p.add_argument("--analysis-mode",default="historical-strict",choices=["historical-strict","modern-reanalysis"]); p.set_defaults(func=command_compare_supplements)
    p=sub.add_parser("compare-modes"); p.add_argument("--baseline-mode",default="historical-strict",choices=["historical-strict","modern-reanalysis"]); p.add_argument("--comparison-mode",default="modern-reanalysis",choices=["historical-strict","modern-reanalysis"]); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--out",default=None); p.set_defaults(func=command_compare_modes)
    p=sub.add_parser("build-api-bundles"); p.add_argument("--analysis-mode",default="historical-strict",choices=["historical-strict","modern-reanalysis"]); p.add_argument("--dataset-id",default="GSE134986"); p.add_argument("--allow-pending-supplements",action="store_true"); p.add_argument("--build-multi-contrast-ri5",action="store_true"); p.set_defaults(func=command_build_api_bundles)
    p=sub.add_parser("build-ri5-bundle"); p.add_argument("--analysis-mode",default="historical-strict",choices=["historical-strict","modern-reanalysis"]); p.add_argument("--dataset-id",default="GSE134986"); p.add_argument("--allow-pending-supplements",action="store_true"); p.set_defaults(func=command_build_ri5_bundle)
    p=sub.add_parser("ingest-empirical-audit"); p.add_argument("--bundle-zip",default=None); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--no-reset",action="store_true"); p.set_defaults(func=command_ingest_empirical_audit)
    p=sub.add_parser("download-fastq"); p.add_argument("--execute",action="store_true"); p.add_argument("--limit",type=int); p.add_argument("--reserve-gb",type=float,default=15.0); p.add_argument("--max-file-gb",type=int,default=30); p.add_argument("--workers",type=int,default=2); p.add_argument("--retries",type=int,default=12); p.set_defaults(func=command_download_fastq)
    p=sub.add_parser("qc-fastq"); p.add_argument("--threads",type=int,default=4); p.add_argument("--timeout",type=int,default=86400); p.set_defaults(func=command_qc)
    p=sub.add_parser("prepare-reference"); p.set_defaults(func=command_prepare_reference)
    p=sub.add_parser("salmon-index"); p.add_argument("--kmer",type=int,default=31); p.add_argument("--historical-strict",action="store_true"); p.add_argument("--timeout",type=int,default=86400); p.set_defaults(func=command_salmon_index)
    p=sub.add_parser("salmon-quant"); p.add_argument("--threads",type=int,default=4); p.add_argument("--library-type",default="A"); p.add_argument("--historical-strict",action="store_true"); p.add_argument("--timeout",type=int,default=86400); p.set_defaults(func=command_salmon_quant)
    p=sub.add_parser("run-deseq2"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--timeout",type=int,default=86400); p.set_defaults(func=command_run_deseq2)
    p=sub.add_parser("summarize-factorial"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--lfc",type=float,default=0.0); p.add_argument("--output",default=None); p.set_defaults(func=command_summarize_factorial)
    p=sub.add_parser("audit-concordance"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--envelope-samples",type=int,default=24); p.add_argument("--relative-spread",type=float,default=0.20); p.set_defaults(func=command_audit_concordance)
    p=sub.add_parser("pathway-core-audit"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--bundle-zip",default=None); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--lfc",type=float,default=0.0); p.add_argument("--noise-sd",type=float,default=0.015); p.add_argument("--relative-span",type=float,default=0.50); p.add_argument("--grid-points",type=int,default=9); p.add_argument("--max-nfev",type=int,default=60); p.add_argument("--duration",type=float,default=10.0); p.add_argument("--dt",type=float,default=0.05); p.set_defaults(func=command_pathway_core_audit)
    p=sub.add_parser("specificity-design-audit"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--bundle-zip",default=None); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--gmt-out",default=None); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--lfc",type=float,default=0.0); p.add_argument("--target-parameters",nargs="+",default=None); p.add_argument("--noise-sd",type=float,default=0.015); p.add_argument("--noise-levels",nargs="+",type=float,default=None); p.add_argument("--relative-span",type=float,default=0.65); p.add_argument("--grid-points",type=int,default=7); p.add_argument("--max-nfev",type=int,default=30); p.add_argument("--duration",type=float,default=10.0); p.add_argument("--dt",type=float,default=0.05); p.set_defaults(func=command_specificity_design_audit)
    p=sub.add_parser("epistasis-budget-audit"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--bundle-zip",default=None); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--gmt-out",default=None); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--lfc",type=float,default=0.0); p.add_argument("--subthreshold-padj",type=float,default=0.20); p.add_argument("--target-parameters",nargs="+",default=None); p.add_argument("--noise-sd",type=float,default=0.015); p.add_argument("--relative-span",type=float,default=0.65); p.add_argument("--grid-points",type=int,default=7); p.add_argument("--max-nfev",type=int,default=30); p.add_argument("--duration",type=float,default=10.0); p.add_argument("--dt",type=float,default=0.05); p.add_argument("--skip-k1-profiles",action="store_true"); p.add_argument("--max-pair-profiles",type=int,default=2); p.set_defaults(func=command_epistasis_budget_audit)
    p=sub.add_parser("heteroscedasticity-hypothesis-audit"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--bundle-zip",default=None); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--gmt-out",default=None); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--lfc",type=float,default=0.0); p.add_argument("--min-global-mean",type=float,default=5.0); p.add_argument("--noise-sd",type=float,default=0.015); p.add_argument("--frontier-grid-points",type=int,default=5); p.add_argument("--frontier-max-nfev",type=int,default=20); p.add_argument("--hypothesis-max-nfev",type=int,default=20); p.add_argument("--mc-seeds",nargs="+",type=int,default=[7, 19]); p.add_argument("--duration",type=float,default=5.0); p.add_argument("--dt",type=float,default=0.05); p.set_defaults(func=command_heteroscedasticity_hypothesis_audit)
    p=sub.add_parser("heteroscedasticity-washout-audit"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--bundle-zip",default=None); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--gmt-out",default=None); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--lfc",type=float,default=0.0); p.add_argument("--min-global-mean",type=float,default=5.0); p.add_argument("--extreme-deviation-log2",type=float,default=4.0); p.add_argument("--noise-sd",type=float,default=0.015); p.add_argument("--frontier-grid-points",type=int,default=5); p.add_argument("--frontier-max-nfev",type=int,default=20); p.add_argument("--hypothesis-max-nfev",type=int,default=20); p.add_argument("--mc-seeds",nargs="+",type=int,default=[7, 19]); p.add_argument("--dt",type=float,default=0.05); p.set_defaults(func=command_heteroscedasticity_washout_audit)
    p=sub.add_parser("correlated-gls-washout-audit"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--bundle-zip",default=None); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--gmt-out",default=None); p.add_argument("--fdr",type=float,default=0.05); p.add_argument("--lfc",type=float,default=0.0); p.add_argument("--min-global-mean",type=float,default=5.0); p.add_argument("--noise-sd",type=float,default=0.015); p.add_argument("--max-nfev",type=int,default=12); p.add_argument("--dt",type=float,default=0.05); p.add_argument("--schedule-ids",nargs="+",default=None); p.add_argument("--run-deseq2-loso",action="store_true"); p.set_defaults(func=command_correlated_gls_washout_audit)
    p=sub.add_parser("residual-bifurcation-robust-gls-audit"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--gmt-out",default=None); p.add_argument("--max-nfev",type=int,default=14); p.add_argument("--dt",type=float,default=0.05); p.add_argument("--no-optimize-temporal",action="store_true"); p.add_argument("--compact",action="store_true"); p.set_defaults(func=command_residual_bifurcation_robust_gls_audit)
    p=sub.add_parser("sample-cov-vif-mc-audit"); p.add_argument("--mode",choices=["historical-strict","modern-reanalysis"],default="historical-strict"); p.add_argument("--output-dir",default=None); p.add_argument("--report",default=None); p.add_argument("--gmt-out",default=None); p.add_argument("--n-mc-replicates",type=int,default=8); p.add_argument("--mc-seed",type=int,default=1501); p.add_argument("--max-nfev",type=int,default=20); p.add_argument("--dt",type=float,default=0.05); p.add_argument("--compact",action="store_true"); p.set_defaults(func=command_sample_cov_vif_mc_audit)
    p=sub.add_parser("audit-tools"); p.set_defaults(func=command_tool_audit)
    p=sub.add_parser("dossier"); p.set_defaults(func=command_dossier)
    args=parser.parse_args()
    args.func(args)

if __name__=="__main__":
    main()
