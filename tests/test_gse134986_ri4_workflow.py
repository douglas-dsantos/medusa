from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from medusa.transcriptomics.gse134986.acquisition import (
    _AllowlistedRedirectHandler, download_file, validate_download_url,
)
from medusa.transcriptomics.gse134986.study import (
    EXPECTED_TITLES,
    GeoSample,
    audit_expected_samples,
    parse_ena_filereport,
    parse_geo_soft,
    reconcile_geo_ena,
    samples_to_csv,
)


def make_samples():
    items = []
    for i, (gsm, title) in enumerate(sorted(EXPECTED_TITLES.items()), 1):
        if title.startswith("WT_"):
            knockdown = "Non-targeting control (1872)"
        elif "DELE1_KD" in title:
            knockdown = "DELE1"
        elif "HRI_KD" in title:
            knockdown = "HRI"
        elif "OMA1_KD" in title:
            knockdown = "OMA1"
        else:
            knockdown = "Non-targeting control (1872)"
        items.append(GeoSample(
            gsm=gsm, title=title, organism="Homo sapiens", source_name="HEK293T",
            cell_type="HEK293T", knockdown=knockdown,
            treatment="oligomycin" if "oligomycin" in title else None,
            treatment_dose="1.25 ng/mL" if "oligomycin" in title else None,
            treatment_duration="16 h" if "oligomycin" in title else None,
            biosample=f"SAMN900000{i:02d}", srx=f"SRX900000{i:02d}",
            library_strategy="RNA-Seq", library_selection="cDNA", instrument_model="Illumina",
        ))
    return items


def load_script_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeResponse:
    def __init__(self, payload: bytes):
        self._buffer = io.BytesIO(payload)
        self.status = 200
        self.headers = {"Content-Length": str(len(payload)), "ETag": '"fixture"', "Last-Modified": "Mon, 01 Jan 2024 00:00:00 GMT"}

    def read(self, size=-1):
        return self._buffer.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._buffer.close()


def test_expected_design_is_28_samples_with_dox_separate():
    samples = make_samples()
    audit = audit_expected_samples(samples)
    assert audit["passed"] is True
    assert audit["expected_sample_count"] == 28
    fields = [s.design_fields() for s in samples]
    factorial = [x for x in fields if x["factorial_eligible"]]
    dox = [x for x in fields if x["separate_dox_analysis"]]
    assert len(factorial) == 24
    assert len(dox) == 4
    assert all(x["control_interpretation"] == "non_targeting_control" for x in fields if x["perturbation"] == "control")
    assert sum(x["condition"] == "oligomycin" for x in factorial) == 12


def test_geo_soft_parser_preserves_explicit_control_characteristic():
    soft = "\n".join([
        "^SAMPLE = GSM3983150",
        "!Sample_title = WT_untreated_2",
        "!Sample_organism = Homo sapiens",
        "!Sample_source_name_ch1 = HEK293T",
        "!Sample_characteristics_ch1 = cell type: HEK293T",
        "!Sample_characteristics_ch1 = gene knockdown: Non targeting control (1872)",
        "!Sample_relation = BioSample: https://www.ncbi.nlm.nih.gov/biosample/SAMN00000001",
        "!Sample_relation = SRA: https://www.ncbi.nlm.nih.gov/sra?term=SRX00000001",
        "^SAMPLE = GSM3983157",
        "!Sample_title = DELE1_KD_untreated_3",
        "!Sample_organism = Homo sapiens",
        "!Sample_source_name_ch1 = HEK293T",
        "!Sample_characteristics_ch1 = gene knockdown: DELE1",
        "!Sample_relation = BioSample: https://www.ncbi.nlm.nih.gov/biosample/SAMN00000002",
        "!Sample_relation = SRA: https://www.ncbi.nlm.nih.gov/sra?term=SRX00000002",
        "",
    ]).encode()
    samples = parse_geo_soft(gzip.compress(soft))
    assert len(samples) == 2
    fields = samples[0].design_fields()
    assert fields["control_interpretation"] == "non_targeting_control"
    assert fields["perturbation"] == "control"
    assert samples[0].biosample == "SAMN00000001"
    assert samples[0].srx == "SRX00000001"


def test_geo_expected_audit_rejects_missing_and_wrong_titles():
    samples = make_samples()
    partial = audit_expected_samples(samples[:-1])
    assert not partial["passed"]
    assert partial["missing_gsm"] == ["GSM3983176"]
    wrong = list(samples)
    wrong[0] = GeoSample(**{**wrong[0].__dict__, "title": "not_the_expected_title"})
    assert not audit_expected_samples(wrong)["passed"]


def test_reconcile_exact_biosample_and_srx_fallback_and_multiple_runs():
    samples = make_samples()
    runs = []
    for i, sample in enumerate(samples, 1):
        runs.append({
            "run_accession": f"SRR9900{i:03d}",
            "experiment_accession": sample.srx,
            "sample_accession": sample.biosample if i % 2 else "",
            "secondary_sample_accession": "",
            "sample_alias": sample.gsm if i % 2 == 0 else "",
            "library_layout": "SINGLE",
            "fastq_ftp": "ftp.sra.ebi.ac.uk/vol1/fastq/test.fastq.gz",
            "fastq_md5": "0" * 32,
            "fastq_bytes": "100",
        })
    # Second run for first biological sample is valid and must not create a second sample.
    extra = dict(runs[0])
    extra["run_accession"] = "SRR999999"
    runs.append(extra)
    rec = reconcile_geo_ena(samples, runs)
    assert rec["passed"]
    assert rec["mapped_sample_count"] == 28
    assert rec["run_count"] == 29
    assert rec["one_gsm_to_multiple_runs_supported"]
    assert sum(x["gsm"] == samples[0].gsm for x in rec["runs"]) == 2


def test_ena_tsv_parser_requires_valid_accessions_and_layout():
    payload = (
        "run_accession\texperiment_accession\tsample_accession\tsecondary_sample_accession\tlibrary_layout\n"
        "SRR123456\tSRX123456\tSAMN123456\t\tSINGLE\n"
    ).encode()
    rows = parse_ena_filereport(payload)
    assert rows[0]["run_accession"] == "SRR123456"
    bad = payload.replace(b"SINGLE", b"UNKNOWN")
    with pytest.raises(ValueError):
        parse_ena_filereport(bad)


def test_download_checks_md5_size_gzip_and_sha256(tmp_path):
    content = gzip.compress(b"fixture fastq\n")
    md5 = hashlib.md5(content, usedforsecurity=False).hexdigest()
    result = download_file(
        "https://ftp.sra.ebi.ac.uk/test.fastq.gz",
        tmp_path / "test.fastq.gz",
        expected_md5=md5,
        expected_size=len(content),
        opener=lambda request, timeout: FakeResponse(content),
    )
    assert result.size_bytes == len(content)
    assert result.sha256 == hashlib.sha256(content).hexdigest()
    assert (tmp_path / "test.fastq.gz").exists()
    assert not (tmp_path / "test.fastq.gz.part").exists()


def test_download_rejects_unapproved_hosts_and_bad_hash(tmp_path):
    with pytest.raises(ValueError):
        validate_download_url("http://ftp.sra.ebi.ac.uk/x.fastq.gz")
    with pytest.raises(ValueError):
        validate_download_url("https://evil.example/x.fastq.gz")
    content = gzip.compress(b"fastq")
    with pytest.raises(RuntimeError):
        download_file(
            "https://ftp.sra.ebi.ac.uk/test.fastq.gz",
            tmp_path / "bad.fastq.gz",
            expected_md5="0" * 32,
            opener=lambda request, timeout: FakeResponse(content),
        )
    assert not (tmp_path / "bad.fastq.gz").exists()


def test_tx2gene_preserves_transcript_version_and_maps_gene_stable_id(tmp_path):
    gtf = tmp_path / "tiny.gtf"
    gtf.write_text(
        'chr1\ttest\tgene\t1\t1000\t.\t+\t.\tgene_id "ENSG000001.5"; gene_name "GENE1";\n'
        'chr1\ttest\ttranscript\t1\t500\t.\t+\t.\tgene_id "ENSG000001.5"; transcript_id "ENST000001.2"; gene_name "GENE1";\n'
        'chr1\ttest\ttranscript\t600\t900\t.\t+\t.\tgene_id "ENSG000001.5"; transcript_id "ENST000002.7"; gene_name "GENE1";\n'
        'chr1\ttest\ttranscript\t910\t990\t.\t+\t.\tgene_id "ENSG000001"; gene_version "5"; transcript_id "ENST000003"; transcript_version "4"; gene_name "GENE1";\n',
        encoding="utf-8",
    )
    out = tmp_path / "tx2gene.tsv"
    ann = tmp_path / "gene_annotation.tsv"
    subprocess.run([
        sys.executable, str(ROOT / "scripts/gse134986/build_tx2gene.py"),
        "--gtf", str(gtf), "--out", str(out), "--gene-annotation-out", str(ann),
    ], check=True, capture_output=True, text=True)
    lines = out.read_text().splitlines()
    assert "ENST000001.2\tENSG000001" in lines
    assert "ENST000002.7\tENSG000001" in lines
    assert "ENST000003.4\tENSG000001" in lines
    assert "GENE1" in ann.read_text()


def test_combine_matrices_checks_exact_samples_genes_and_emits_log2(tmp_path):
    samples = tmp_path / "samples.csv"
    samples.write_text(
        "sample_id,sample_title\nGSM000001,CTRL_1\nGSM000002,TREAT_1\n", encoding="utf-8"
    )
    m1 = tmp_path / "m1.csv"
    m2 = tmp_path / "m2.csv"
    m1.write_text("gene_id,gene_symbol,GSM000001\nENSG1,G1,3\nENSG2,G2,0\n", encoding="utf-8")
    m2.write_text("gene_id,gene_symbol,GSM000002\nENSG1,G1,7\nENSG2,G2,1\n", encoding="utf-8")
    out = tmp_path / "combined.csv"
    log2 = tmp_path / "combined_log2.csv"
    subprocess.run([
        sys.executable, str(ROOT / "scripts/gse134986/combine_processed_matrices.py"),
        "--sample-manifest", str(samples), "--matrix1", str(m1), "--matrix2", str(m2),
        "--out", str(out), "--log2-out", str(log2),
    ], check=True, capture_output=True, text=True)
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert len(rows) == 2
    assert rows[0]["GSM000001"] == "3.0"
    lrows = list(csv.DictReader(log2.open(encoding="utf-8")))
    assert float(lrows[0]["GSM000001"]) == pytest.approx(2.0)
    assert float(lrows[0]["GSM000002"]) == pytest.approx(3.0)


def test_supplement_comparison_accepts_paper_bh_column_and_reports_diagnostics(tmp_path):
    mod = load_script_module(ROOT / "scripts/gse134986/compare_supplementary.py", "ri4_compare")
    rows = []
    for i in range(20):
        rows.append({
            "Gene Identifiers": f"ENSG{i:06d}",
            "Mean normalized counts": str(100 + i),
            "log2 fold change": str(i / 10),
            "P value": "0.01",
            "P value adjusted for multiple testing using the Benjamini-Hochberg procedure": "0.04",
        })
    fields = list(rows[0])
    for name in ("published.csv", "computed.csv"):
        with (tmp_path / name).open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader(); writer.writerows(rows)
    ref = mod.parse_result(tmp_path / "published.csv")
    calc = mod.parse_result(tmp_path / "computed.csv")
    report = mod.compare(ref, calc)
    assert report["common_gene_count"] == 20
    assert report["log2fc_spearman_rho"] == pytest.approx(1.0)
    assert report["significant_gene_jaccard_fdr05"] == pytest.approx(1.0)
    assert report["comparison_is_diagnostic_only"]


def test_build_api_bundles_preserves_distinct_expression_and_de_sources(tmp_path):
    import zipfile
    sample_manifest = tmp_path / "samples.csv"
    rows = []
    for i, (gsm, title) in enumerate(sorted(EXPECTED_TITLES.items()), start=1):
        if title.startswith("WT_"):
            perturbation = "control"
        elif title.startswith("DELE1_KD"):
            perturbation = "DELE1_KD"
        elif title.startswith("HRI_KD"):
            perturbation = "HRI_KD"
        else:
            perturbation = "OMA1_KD"
        condition = title.split("_")[1].lower() if "DOX" not in title else ("dox_0" if "DOX_0" in title else "dox_50")
        replicate = title.rsplit("_", 1)[-1]
        rows.append({"sample_id": gsm, "sample_title": title, "perturbation": perturbation,
                     "condition": condition, "replicate_number": replicate})
    with sample_manifest.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)

    matrix = tmp_path / "log2.csv"
    with matrix.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream); writer.writerow(["gene_id", "gene_symbol", *[x["sample_id"] for x in rows]])
        writer.writerow(["ENSG000001", "GENE1", *[1.0] * 28])
    quant_files = []
    quant_records = []
    fastq_files = []
    for row in rows:
        qf = tmp_path / f"{row['sample_id']}_quant.sf"
        qf.write_text("Name\tLength\tEffectiveLength\tTPM\tNumReads\nENST000001.1\t100\t90\t1.0\t2.0\n", encoding="utf-8")
        digest = hashlib.sha256(qf.read_bytes()).hexdigest()
        fastq = tmp_path / f"{row['sample_id']}_R1.fastq.gz"
        fastq.write_bytes(gzip.compress(b"@synthetic\nACGT\n+\n!!!!\n"))
        fastq_sha = hashlib.sha256(fastq.read_bytes()).hexdigest()
        fastq_files.append(fastq)
        quant_records.append({"sample_id": row["sample_id"], "quant_sf": str(qf), "quant_sf_sha256": digest,
                              "run_accessions": [f"SRR{i:08d}"],
                              "input_fastq_artifacts": [{"path": str(fastq), "sha256": fastq_sha,
                                                          "size_bytes": fastq.stat().st_size}]})
        quant_files.append(qf)
    quant_manifest = tmp_path / "quant_manifest.json"
    quant_manifest.write_text(json.dumps({"version": "salmon 1.11.0", "option_noLengthCorrection": True,
                                          "samples": quant_records}), encoding="utf-8")
    matrix_manifest = tmp_path / "matrix_manifest.json"
    matrix_manifest.write_text(json.dumps({"log2_matrix": {"sha256": hashlib.sha256(matrix.read_bytes()).hexdigest()}}), encoding="utf-8")

    published_dir = tmp_path / "published"; published_dir.mkdir()
    published_records = []
    for table in ("1", "2", "5", "6", "7"):
        published_file = published_dir / f"1556365_SuppTable{table}.csv"
        published_file.write_text("Gene Identifiers,log2 fold change,adjusted p value\nENSG000001,1.0,0.04\n", encoding="utf-8")
        published_records.append({"filename": published_file.name, "url": f"https://pmc.ncbi.nlm.nih.gov/{published_file.name}",
                                  "size_bytes": published_file.stat().st_size,
                                  "sha256": hashlib.sha256(published_file.read_bytes()).hexdigest()})
    supplementary_manifest = published_dir / "supplementary_manifest.json"
    supplementary_manifest.write_text(json.dumps({"files": published_records}), encoding="utf-8")

    analysis = tmp_path / "analysis"; analysis.mkdir()
    (analysis / "software_versions.csv").write_text("R,tximport,DESeq2\n4.4.0,1.30.0,1.42.0\n", encoding="utf-8")
    (analysis / "replication_run_summary.csv").write_text("analysis,n_samples\n" + "\n".join([f"contrast_{i},6" for i in range(5)]) + "\n", encoding="utf-8")
    filenames = [
        "supp_table_1_dox50_vs_dox0.csv",
        "supp_table_2_control_oligomycin_vs_untreated.csv",
        "supp_table_5_oma1_kd_oligomycin_vs_untreated.csv",
        "supp_table_6_dele1_kd_oligomycin_vs_untreated.csv",
        "supp_table_7_hri_kd_oligomycin_vs_untreated.csv",
    ]
    for name in filenames:
        (analysis / name).write_text("gene_id,log2FoldChange,pvalue,padj\nENSG000001,1.0,0.01,0.04\n", encoding="utf-8")
    out = tmp_path / "bundles"
    subprocess.run([
        sys.executable, str(ROOT / "scripts/gse134986/build_api_bundles.py"),
        "--sample-manifest", str(sample_manifest), "--log2-matrix", str(matrix),
        "--matrix-manifest", str(matrix_manifest), "--quant-manifest", str(quant_manifest),
        "--supplementary-manifest", str(supplementary_manifest),
        "--analysis-dir", str(analysis), "--analysis-mode", "modern-reanalysis", "--outdir", str(out),
    ], check=True, capture_output=True, text=True)
    manifest = json.loads((out / "api_bundle_manifest.json").read_text())
    assert len(manifest["bundles"]) == 5
    assert all(x["status"] == "bundle_ready" for x in manifest["bundles"])
    assert "separate" in manifest["critical_source_separation"].lower()
    with zipfile.ZipFile(out / "SUPPTABLE2_CONTROL_OLIGOMYCIN.zip") as archive:
        meta = json.loads(archive.read("metadata.json"))
        assert meta["analysis_mode"] == "modern-reanalysis"
        assert meta["expression_matrix_source"]["data_level"] == "log2_normalized"
        assert meta["differential_results_source"]["quantification_version"] == "salmon 1.11.0"
        assert "separate from GEO normalized expression matrix" in meta["differential_results_source"]["input_method"]
        assert len(meta["quantification_provenance"]["fastq_input_artifacts"]) == 1
        assert meta["quantification_provenance"]["run_accessions"]
        assert meta["published_supplementary_source"]["sha256"]
        assert meta["computed_differential_results_source"]["sha256"]
        assert meta["bundle_artifact_hashes"]["expression_matrix.csv"]
        assert "tmp_path" not in json.dumps(meta)
    # A post-quantification change in an input FASTQ must block bundle generation.
    fastq_files[0].write_bytes(gzip.compress(b"modified synthetic read\n"))
    rerun = subprocess.run([
        sys.executable, str(ROOT / "scripts/gse134986/build_api_bundles.py"),
        "--sample-manifest", str(sample_manifest), "--log2-matrix", str(matrix),
        "--matrix-manifest", str(matrix_manifest), "--quant-manifest", str(quant_manifest),
        "--supplementary-manifest", str(supplementary_manifest),
        "--analysis-dir", str(analysis), "--analysis-mode", "modern-reanalysis", "--outdir", str(out),
    ], capture_output=True, text=True)
    assert rerun.returncode != 0
    assert "FASTQ input missing or modified" in (rerun.stderr + rerun.stdout)


def test_salmon_command_preserves_paired_read_mate_order_and_multiple_runs():
    workflow = load_script_module(ROOT / "scripts/gse134986/workflow.py", "ri4_workflow_helpers")
    cmd = workflow.build_salmon_quant_command(
        "PAIRED", ["run1_R1.fastq.gz", "run1_R2.fastq.gz", "run2_R1.fastq.gz", "run2_R2.fastq.gz"],
        Path("salmon_index"), "A", 8, Path("quant_out"),
    )
    one_idx = cmd.index("-1")
    two_idx = cmd.index("-2")
    assert cmd[one_idx + 1:one_idx + 3] == ["run1_R1.fastq.gz", "run2_R1.fastq.gz"]
    assert cmd[two_idx + 1:two_idx + 3] == ["run1_R2.fastq.gz", "run2_R2.fastq.gz"]
    assert "--noLengthCorrection" in cmd
    assert cmd.index("-l") < one_idx < two_idx
    with pytest.raises(ValueError):
        workflow.build_salmon_quant_command("PAIRED", ["only_R1.fastq.gz"], Path("idx"), "A", 2, Path("out"))
    workflow.validate_run_fastq_layout("PAIRED", ["SRR123_R1.fastq.gz", "SRR123_R2_001.fastq.gz"], "SRR123")
    with pytest.raises(RuntimeError, match="Cannot identify R1/R2"):
        workflow.validate_run_fastq_layout("PAIRED", ["readA.fastq.gz", "readB.fastq.gz"], "SRR123")
    with pytest.raises(RuntimeError, match="mate order is invalid"):
        workflow.validate_run_fastq_layout("PAIRED", ["SRR123_R2.fastq.gz", "SRR123_R1.fastq.gz"], "SRR123")


def test_download_url_rejects_nonstandard_https_port():
    with pytest.raises(ValueError):
        validate_download_url("https://ftp.sra.ebi.ac.uk:8443/example.fastq.gz")


def test_workflow_cli_exposes_reproducible_commands():
    result = subprocess.run([sys.executable, str(ROOT / "scripts/gse134986/workflow.py"), "--help"],
                            check=True, capture_output=True, text=True)
    for command in ["resolve", "download-processed", "download-fastq", "prepare-reference",
                    "salmon-quant", "run-deseq2", "compare-supplements", "build-api-bundles",
                    "build-ri5-bundle", "ingest-empirical-audit", "audit-concordance", "pathway-core-audit",
                    "specificity-design-audit", "dossier"]:
        assert command in result.stdout


def test_analysis_plan_manifest_and_software_lock_are_valid_json():
    for path in [ROOT / "docs/gse134986/contrast_plan_v1.json",
                 ROOT / "docs/gse134986/study_manifest_v1.json",
                 ROOT / "docs/gse134986/software-lock.json"]:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data
    plan = json.loads((ROOT / "docs/gse134986/contrast_plan_v1.json").read_text())
    assert len(plan["primary_contrasts"]) == 5
    assert plan["secondary_reanalysis"]["sample_count"] == 24
    assert plan["model_calibration_authorized"] is False


def test_redirect_handler_rejects_unapproved_redirect_hosts():
    from urllib.request import Request

    handler = _AllowlistedRedirectHandler()
    request = Request("https://ftp.sra.ebi.ac.uk/source.fastq.gz")
    with pytest.raises(ValueError):
        handler.redirect_request(request, None, 302, "Found", {}, "https://evil.example/payload")
    allowed = handler.redirect_request(
        request, None, 302, "Found", {}, "https://www.ebi.ac.uk/approved/path"
    )
    assert allowed is not None
    assert allowed.full_url == "https://www.ebi.ac.uk/approved/path"


def test_geo_audit_rejects_duplicate_gsm_records():
    samples = make_samples()
    duplicate = audit_expected_samples([*samples, samples[0]])
    assert not duplicate["passed"]
    assert duplicate["duplicate_gsm"] == [samples[0].gsm]
    assert duplicate["observed_sample_count"] == 29
    assert duplicate["unique_gsm_count"] == 28


def test_directory_manifest_is_deterministic_and_detects_mutation(tmp_path):
    workflow = load_script_module(ROOT / "scripts/gse134986/workflow.py", "ri4_manifest_helpers")
    directory = tmp_path / "index"
    directory.mkdir()
    (directory / "a.bin").write_bytes(b"alpha")
    (directory / "nested").mkdir()
    (directory / "nested" / "b.bin").write_bytes(b"beta")
    first = workflow.directory_manifest(directory)
    second = workflow.directory_manifest(directory)
    assert first == second
    assert first["file_count"] == 2
    (directory / "nested" / "b.bin").write_bytes(b"changed")
    third = workflow.directory_manifest(directory)
    assert third["sha256"] != first["sha256"]


def test_deseq2_script_declares_historical_versions_and_separate_pairwise_models():
    script = (ROOT / "scripts/gse134986/run_deseq2.R").read_text(encoding="utf-8")
    assert 'tximport="1.8.0"' in script
    assert 'DESeq2="1.20.0"' in script
    assert 'design=~condition' in script or 'design = ~condition' in script
    assert 'rowSums(counts(dds)) > 10' in script
    assert 'alpha=0.1' in script
    assert 'replication_specs' in script
    assert 'n_control=2, n_treated=2' in script
    assert 'n_control=3, n_treated=3' in script
    assert 'secondary factorial reanalysis' in script.lower()
    assert 'tolower(x)' in script


def test_empty_dossier_stays_partial_and_never_opens_calibration(tmp_path):
    result = subprocess.run([
        sys.executable, str(ROOT / "scripts/gse134986/workflow.py"),
        "--workdir", str(tmp_path / "empty-study"), "dossier",
    ], check=True, capture_output=True, text=True)
    dossier = json.loads((tmp_path / "empty-study" / "reports" / "research_dossier.json").read_text())
    assert dossier["status"] == "research_workflow_partial"
    assert dossier["gates"]["model_calibration_authorized"] is False
    assert dossier["gates"]["biological_validation_passed"] is False
    assert "salmon_quant_completed_and_hash_verified" in dossier["unmet_requirements"]
    assert "api_bundles_created_and_hash_verified" in dossier["unmet_requirements"]


def test_dossier_rejects_pow_html_supplementary_tables(tmp_path):
    import hashlib
    pub_dir = tmp_path / "study" / "published_reference"
    pub_dir.mkdir(parents=True, exist_ok=True)
    html_pow = b"<!DOCTYPE html><html><script id='cloudpmc-viewer-pow'>POW_CHALLENGE='x'</script></html>"
    records = []
    for table in ("1", "2", "5", "6", "7"):
        name = f"1556365_SuppTable{table}.csv"
        path = pub_dir / name
        path.write_bytes(html_pow)
        records.append({
            "table": table,
            "filename": name,
            "sha256": hashlib.sha256(html_pow).hexdigest(),
            "size_bytes": len(html_pow),
        })
    (pub_dir / "supplementary_manifest.json").write_text(
        json.dumps({"files": records}), encoding="utf-8"
    )
    subprocess.run(
        [sys.executable, str(ROOT / "scripts/gse134986/workflow.py"), "--workdir", str(tmp_path / "study"), "dossier"],
        check=True, capture_output=True, text=True,
    )
    dossier = json.loads((tmp_path / "study" / "reports" / "research_dossier.json").read_text(encoding="utf-8"))
    assert dossier["status"] == "research_workflow_partial"
    assert dossier["gates"]["supplementary_tables_acquired_and_hash_verified"] is False
    assert "supplementary_tables_acquired_and_hash_verified" in dossier["unmet_requirements"]


def test_build_api_bundles_rejects_pow_html_supplementary_tables(tmp_path):
    from medusa.transcriptomics.gse134986.acquisition import validate_supplementary_csv_file
    bundle_mod = load_script_module(ROOT / "scripts/gse134986/build_api_bundles.py", "ri4_build_api_bundles")
    assert bundle_mod.validate_supplementary_csv_file is validate_supplementary_csv_file
    bad_csv = tmp_path / "1556365_SuppTable1.csv"
    bad_csv.write_text("<!doctype html><html><body>cloudpmc-viewer-pow</body></html>", encoding="utf-8")
    try:
        validate_supplementary_csv_file(bad_csv)
    except ValueError as exc:
        assert "Proof-of-Work" in str(exc) or "HTML" in str(exc)
    else:
        raise AssertionError("HTML PoW payload was accepted as CSV")


def test_download_file_resumes_truncated_stream_via_http_range(tmp_path):
    content = gzip.compress(b"resumed fastq payload\n" * 16)
    md5 = hashlib.md5(content, usedforsecurity=False).hexdigest()
    split_at = len(content) // 2
    seen_ranges: list[str | None] = []

    class RangeResponse:
        def __init__(self, body: bytes, status: int, headers: dict[str, str]):
            self._body = body
            self._pos = 0
            self.status = status
            self.headers = headers

        def read(self, n: int = -1) -> bytes:
            if n < 0:
                chunk = self._body[self._pos:]
                self._pos = len(self._body)
                return chunk
            chunk = self._body[self._pos:self._pos + n]
            self._pos += len(chunk)
            return chunk

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def flaky_opener(request, timeout):
        range_hdr = request.headers.get("Range")
        seen_ranges.append(range_hdr)
        if range_hdr is None:
            return RangeResponse(content[:split_at], 200, {"Content-Length": str(len(content))})
        assert range_hdr == f"bytes={split_at}-"
        return RangeResponse(
            content[split_at:],
            206,
            {"Content-Range": f"bytes {split_at}-{len(content) - 1}/{len(content)}"},
        )

    dest = tmp_path / "resumed.fastq.gz"
    result = download_file(
        "https://ftp.sra.ebi.ac.uk/resumed.fastq.gz",
        dest,
        expected_md5=md5,
        expected_size=len(content),
        retries=3,
        opener=flaky_opener,
    )
    assert seen_ranges == [None, f"bytes={split_at}-"]
    assert result.size_bytes == len(content)
    assert dest.read_bytes() == content
    assert not (tmp_path / "resumed.fastq.gz.part").exists()
