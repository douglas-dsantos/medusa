from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/gse134986/preflight_env.py"
spec = importlib.util.spec_from_file_location("medusa_ri4_preflight", SCRIPT)
module = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(module)


def test_metadata_preflight_can_be_ready_with_mocked_network(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "read_memory_bytes", lambda: 16 * 1024**3)
    report = module.build_report(
        phase="metadata",
        workdir=tmp_path,
        min_free_gb=0.1,
        check_network=True,
        network_checker=lambda url: {"ok": True, "host": "fixture"},
    )
    assert report["status"] == "ready_for_next_stage"
    assert report["blockers"] == []
    assert report["host"]["recommended_threads"] == 2


def test_full_preflight_blocks_when_historical_tools_are_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "read_memory_bytes", lambda: 16 * 1024**3)
    monkeypatch.setattr(module, "probe_command", lambda name, version_args=("--version",): {"available": False, "command": name})
    monkeypatch.setattr(module, "probe_r_packages", lambda: {"available": False, "packages": {}})
    report = module.build_report(
        phase="full",
        workdir=tmp_path,
        min_free_gb=0.1,
        check_network=True,
        network_checker=lambda url: {"ok": True, "host": "fixture"},
    )
    assert report["status"] == "blocked"
    assert any("salmon" in x.lower() for x in report["blockers"])
    assert any("Rscript" in x for x in report["blockers"])


def test_skip_network_is_never_reported_as_ready(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "read_memory_bytes", lambda: 16 * 1024**3)
    report = module.build_report(
        phase="metadata", workdir=tmp_path, min_free_gb=0.1, check_network=False
    )
    assert report["status"] == "blocked"
    assert any("not checked" in x.lower() for x in report["blockers"])


def test_bad_phase_rejected(tmp_path):
    try:
        module.build_report(phase="invalid", workdir=tmp_path)
    except ValueError as exc:
        assert "phase" in str(exc)
    else:
        raise AssertionError("invalid phase was accepted")


def test_preflight_cli_writes_machine_readable_report(tmp_path):
    import subprocess
    import sys
    output = tmp_path / "preflight.json"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--phase", "metadata", "--skip-network",
         "--workdir", str(tmp_path / "work"), "--min-free-gb", "0",
         "--json-out", str(output)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2
    assert output.is_file()
    payload = __import__("json").loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "blocked"
    assert "network" in payload["warnings"][0].lower() or payload["blockers"]


def test_full_preflight_ready_with_historical_salmon_and_r_packages(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "read_memory_bytes", lambda: 16 * 1024**3)
    versions = {
        "salmon": "salmon 0.14.1",
        "fastqc": "FastQC v0.13.0",
        "multiqc": "multiqc, version 1.19",
        "Rscript": "R scripting front-end version 3.5.1 (2018-07-02)",
        "fasterq-dump": None,
    }

    def fake_probe(name, version_args=("--version",)):
        ver = versions.get(name)
        if ver is None:
            return {"available": False, "command": name}
        return {"available": True, "command": name, "version_output": ver, "returncode": 0}

    monkeypatch.setattr(module, "probe_command", fake_probe)
    monkeypatch.setattr(
        module,
        "probe_r_packages",
        lambda: {"available": True, "packages": {"tximport": "1.8.0", "DESeq2": "1.20.0", "jsonlite": "1.6.1"}},
    )
    report = module.build_report(
        phase="full",
        workdir=tmp_path,
        min_free_gb=0.0,
        check_network=True,
        network_checker=lambda url: {"ok": True, "host": "fixture", "http_status": 200},
    )
    assert report["status"] == "ready_for_next_stage"
    assert report["blockers"] == []
