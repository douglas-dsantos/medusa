"""Tests for Track 1 R reference validation scripts and Track 2 read-only summary APIs."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from medusa.domain.r_reference_status import collect_r_reference_checks
from medusa.security import Actor, get_current_actor

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRATCH_ENV_R_REF = Path.home() / ".local/share/mamba/envs/medusa-r-ref/bin/Rscript"
SCRATCH_ENV_RI4_HIST = Path.home() / ".local/share/mamba/envs/medusa-ri4-historical/bin/Rscript"
SCRATCH_ENV_RI4_MOD = Path.home() / ".local/share/mamba/envs/medusa-ri4-modern/bin/Rscript"


def _find_rscript(env_var: str, fallback: Path) -> str | None:
    override = os.environ.get(env_var)
    if override and Path(override).is_file():
        return override
    if fallback.is_file():
        return str(fallback)
    return shutil.which("Rscript")


def _r_has_packages(rscript: str | None, packages: tuple[str, ...]) -> bool:
    if not rscript:
        return False
    checks = ",".join(f'requireNamespace("{p}", quietly=TRUE)' for p in packages)
    expr = f"quit(status = ifelse(all(c({checks})), 0, 1))"
    proc = subprocess.run([rscript, "--vanilla", "-e", expr], capture_output=True, text=True, check=False)
    return proc.returncode == 0


_R_REF_EXE = _find_rscript("MEDUSA_R_REF_RSCRIPT", SCRATCH_ENV_R_REF)
_R_HIST_EXE = _find_rscript("MEDUSA_RI4_HIST_RSCRIPT", SCRATCH_ENV_RI4_HIST)
_R_MOD_EXE = _find_rscript("MEDUSA_RI4_MOD_RSCRIPT", SCRATCH_ENV_RI4_MOD)

HAS_METAFOR = _r_has_packages(_R_REF_EXE, ("metafor",))
HAS_CLUBSANDWICH = _r_has_packages(_R_REF_EXE, ("clubSandwich",))
HAS_V434_PKGS = _r_has_packages(_R_REF_EXE, ("jsonlite", "pimeta", "edgemeta"))
HAS_V438_PKGS = _r_has_packages(_R_REF_EXE, ("jsonlite", "pimeta", "cdmeta", "metafor"))
HAS_SEQCOMP = _r_has_packages(_R_REF_EXE, ("seqcomp",))
HAS_HIST_DESEQ2 = _r_has_packages(_R_HIST_EXE, ("DESeq2", "tximport", "jsonlite"))
HAS_MOD_DESEQ2 = _r_has_packages(_R_MOD_EXE, ("DESeq2", "tximport", "jsonlite"))


@pytest.mark.skipif(not HAS_METAFOR, reason="metafor 5.2-1 R environment not available")
def test_v427_reml_metafor_reference_passes():
    assert _R_REF_EXE is not None
    proc = subprocess.run(
        [
            _R_REF_EXE,
            str(REPO_ROOT / "scripts" / "validate_reml_metafor_v427.R"),
            str(REPO_ROOT / "results" / "reml_metafor_fixture_v427.csv"),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    assert "external comparison status: passed" in proc.stdout
    assert "Harville REML Jacobian alignment" in proc.stdout


@pytest.mark.skipif(not HAS_METAFOR, reason="metafor 5.2-1 R environment not available")
def test_v428_profile_likelihood_metafor_reference_passes():
    assert _R_REF_EXE is not None
    proc = subprocess.run(
        [
            _R_REF_EXE,
            str(REPO_ROOT / "scripts" / "validate_profile_likelihood_metafor_v428.R"),
            str(REPO_ROOT),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    assert "external profile validation: passed" in proc.stdout
    assert "Harville REML Jacobian alignment" in proc.stdout


@pytest.mark.skipif(not HAS_V438_PKGS, reason="v438 R packages (pimeta, cdmeta, metafor, jsonlite) not available")
def test_v438_predictive_design_r_crosscheck_passes_in_tmp_path(tmp_path: Path):
    assert _R_REF_EXE is not None
    fixture_csv = tmp_path / "v438_fixture.csv"
    py_json = tmp_path / "v438_py.json"
    r_csv = tmp_path / "v438_r.csv"
    cmp_json = tmp_path / "v438_cmp.json"

    exp = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "export_predictive_design_fixture_v438.py"), "--csv", str(fixture_csv), "--json", str(py_json)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert exp.returncode == 0, exp.stderr

    r_run = subprocess.run(
        [_R_REF_EXE, str(REPO_ROOT / "scripts" / "run_r_reference_validation_v438.R"), str(fixture_csv), str(r_csv), "25000"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_run.returncode == 0, r_run.stderr

    cmp_run = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "compare_reference_outputs_v438.py"), "--python", str(py_json), "--r-csv", str(r_csv), "--out", str(cmp_json)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert cmp_run.returncode == 0, cmp_run.stderr
    report = json.loads(cmp_json.read_text(encoding="utf-8"))
    assert report["status"] == "pass"
    assert report["clinical_use_authorized"] is False


@pytest.mark.skipif(not HAS_CLUBSANDWICH, reason="clubSandwich 0.7.0 R package not available")
def test_v426_cr2_clubsandwich_reference_passes():
    assert _R_REF_EXE is not None
    proc = subprocess.run(
        [_R_REF_EXE, "--vanilla", str(REPO_ROOT / "scripts" / "validate_cr2_clubsandwich_v426.R")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    assert "PASS: MEDUSA V4.26.0 CR2 fixture matches clubSandwich 0.7.0" in proc.stdout


@pytest.mark.skipif(not HAS_V434_PKGS, reason="v434 R packages (jsonlite, pimeta, edgemeta) not available")
def test_v434_pimeta_and_edgemeta_crosscheck_passes(tmp_path: Path):
    assert _R_REF_EXE is not None
    py_json = tmp_path / "v434_py.json"
    r_json = tmp_path / "v434_r.json"
    cmp_json = tmp_path / "v434_cmp.json"

    exp = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "run_python_reference_fixture_v434.py"),
            "--fixture",
            str(REPO_ROOT / "examples" / "v434_reference_fixture.json"),
            "--output",
            str(py_json),
            "--pcd-draws",
            "200000",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert exp.returncode == 0, exp.stderr

    r_run = subprocess.run(
        [
            _R_REF_EXE,
            "--vanilla",
            str(REPO_ROOT / "scripts" / "run_r_reference_crosscheck_v434.R"),
            str(REPO_ROOT / "examples" / "v434_reference_fixture.json"),
            str(r_json),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_run.returncode == 0, r_run.stderr

    cmp_run = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "compare_reference_outputs_v434.py"),
            "--python",
            str(py_json),
            "--r",
            str(r_json),
            "--output",
            str(cmp_json),
            "--absolute-tolerance",
            "0.05",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert cmp_run.returncode == 0, f"stdout:\n{cmp_run.stdout}\nstderr:\n{cmp_run.stderr}\ncmp:\n{cmp_json.read_text(encoding='utf-8') if cmp_json.exists() else ''}"
    report = json.loads(cmp_json.read_text(encoding="utf-8"))
    assert report["status"] == "pass"
    assert report["package_versions"]["pimeta"] == "1.1.3"
    assert report["package_versions"]["edgemeta"] == "1.0"
    assert report["clinical_use_authorized"] is False


@pytest.mark.skipif(not HAS_SEQCOMP, reason="seqcomp 0.3.0 R package not available")
def test_v441_seqcomp_reference_runs_cleanly(tmp_path: Path):
    assert _R_REF_EXE is not None
    out_csv = tmp_path / "v441_seqcomp_out.csv"
    proc = subprocess.run(
        [
            _R_REF_EXE,
            "--vanilla",
            str(REPO_ROOT / "scripts" / "run_seqcomp_reference_v441.R"),
            str(REPO_ROOT / "results" / "v441_smoke" / "seqcomp_pairs.csv"),
            str(out_csv),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    assert "Wrote 360 sequential confidence-sequence rows across 18 endpoints" in proc.stdout
    lines = out_csv.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 361
    assert "seqcomp::cs_asymptotic" in lines[1]


def test_r_reference_status_flags_missing_packages_fail_closed(monkeypatch):
    from medusa.domain import r_reference_status

    monkeypatch.setattr(
        r_reference_status,
        "_probe_r_environment",
        lambda exe: {
            "available": True,
            "path": exe,
            "r_version": "4.5.3",
            "packages": {"metafor": "5.2.1", "jsonlite": "2.0.0"},
            "error": None,
        },
    )
    checks = r_reference_status.collect_r_reference_checks(repo_root=REPO_ROOT)
    by_id = {s["script_id"]: s for s in checks["scripts"]}
    assert by_id["V4.27"]["status"] == "ready_or_verified"
    assert by_id["V4.26"]["status"] == "blocked_missing_packages"
    assert by_id["V4.26"]["missing_packages"] == ["clubSandwich"]
    assert by_id["V4.41"]["status"] == "blocked_missing_packages"
    assert by_id["V4.41"]["missing_packages"] == ["seqcomp"]


@pytest.mark.skipif(not (HAS_HIST_DESEQ2 and HAS_MOD_DESEQ2), reason="GSE134986 historical/modern R envs not available")
def test_gse134986_preflight_historical_detects_exact_r_pins_without_network(tmp_path: Path):
    assert _R_HIST_EXE is not None
    out_json = tmp_path / "preflight.json"
    env = dict(os.environ)
    env["PATH"] = f"{Path(_R_HIST_EXE).parent}:{env.get('PATH', '')}"
    subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "gse134986" / "preflight_env.py"),
            "--phase",
            "full",
            "--skip-network",
            "--workdir",
            str(REPO_ROOT / "data" / "GSE134986"),
            "--json-out",
            str(out_json),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["r_packages"]["packages"]["DESeq2"] == "1.20.0"
    assert payload["r_packages"]["packages"]["tximport"] == "1.8.0"


def test_gse134986_ri_reports_and_r_reference_api_endpoints(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("viewer-user", "viewer")

    ri_resp = client.get("/biology/transcriptomics/gse134986/ri-reports")
    assert ri_resp.status_code == 200, ri_resp.text
    ri_data = ri_resp.json()
    assert ri_data["study"] == "GSE134986"
    assert ri_data["total_report_count"] == 10
    assert ri_data["epistemic_boundaries"]["clinical_use_authorized"] is False
    assert ri_data["epistemic_boundaries"]["calibration_gate"]["status"] == "blocked"
    if ri_data["available_report_count"] > 0:
        assert ri_data["bundle"]["frozen_integrity_verified"] is True
        detail = client.get("/biology/transcriptomics/gse134986/ri-reports/RI14")
        assert detail.status_code == 200, detail.text
        assert detail.json()["stage"] == "RI14"
        assert detail.json()["clinical_use_authorized"] is False

    missing = client.get("/biology/transcriptomics/gse134986/ri-reports/RI99")
    assert missing.status_code == 404

    r_resp = client.get("/biological-network/evidence-synthesis/r-reference-checks")
    assert r_resp.status_code == 200, r_resp.text
    r_data = r_resp.json()
    assert r_data["synthetic_only"] is True
    assert r_data["clinical_use_authorized"] is False
    assert r_data["production_pooling_authorized"] is False
    assert r_data["summary"]["total_scripts"] == 8

    # Seed one benchmark as curator and verify list endpoints return valid digest rows to viewer
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("bench-curator", "curator")
    p_post = client.post(
        "/biological-network/evidence-synthesis/profile-likelihood-benchmarks",
        json={"benchmark_id": "PROFILE-LIST-TEST-01", "configuration": {"profile_grid_points": 21, "joint_grid_points": 9}},
    )
    assert p_post.status_code == 201, p_post.text

    client.app.dependency_overrides[get_current_actor] = lambda: Actor("bench-viewer", "viewer")
    p_list = client.get("/biological-network/evidence-synthesis/profile-likelihood-benchmarks")
    assert p_list.status_code == 200, p_list.text
    assert p_list.json()["total_returned"] == 1
    assert p_list.json()["items"][0]["benchmark_id"] == "PROFILE-LIST-TEST-01"
    assert p_list.json()["items"][0]["benchmark_digest_valid"] is True
    assert p_list.json()["items"][0]["clinical_use_authorized"] is False

    v_list = client.get("/biological-network/evidence-synthesis/variance-component-benchmarks")
    assert v_list.status_code == 200, v_list.text
    assert v_list.json()["total_returned"] == 0

