#!/usr/bin/env python3
"""Environment preflight for the MEDUSA GSE134986 RI4 workflow.

This utility checks local prerequisites without downloading study data or starting
large jobs. It is deliberately stdlib-only so it can run before the MEDUSA venv
and external bioinformatics tools are installed.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

REQUIRED_PYTHON = (3, 11)
HISTORICAL_R_PACKAGES = {
    "tximport": "1.8.0",
    "DESeq2": "1.20.0",
}
HISTORICAL = {
    "salmon": "0.14.1",
    **HISTORICAL_R_PACKAGES,
}
NETWORK_TARGETS = {
    "NCBI_GEO": "https://www.ncbi.nlm.nih.gov/geo/",
    "ENA": "https://www.ebi.ac.uk/ena/portal/api/",
    "PMC": "https://pmc.ncbi.nlm.nih.gov/",
    "ENSEMBL": "https://ftp.ensembl.org/pub/release-97/",
}


def read_memory_bytes() -> int | None:
    """Best-effort available memory estimate, without mandatory psutil."""
    if sys.platform.startswith("linux"):
        try:
            values: dict[str, int] = {}
            with open("/proc/meminfo", encoding="ascii") as handle:
                for line in handle:
                    key, raw = line.split(":", 1)
                    if key in {"MemAvailable", "MemTotal"}:
                        values[key] = int(raw.strip().split()[0]) * 1024
            return values.get("MemAvailable") or values.get("MemTotal")
        except (OSError, ValueError, IndexError):
            pass
    try:
        import psutil  # type: ignore

        return int(psutil.virtual_memory().available)
    except Exception:
        return None


def resolve_existing_path(path: Path) -> Path:
    candidate = path.expanduser().resolve()
    while not candidate.exists() and candidate != candidate.parent:
        candidate = candidate.parent
    return candidate


def check_https(url: str, timeout: float = 8.0) -> dict:
    """Check DNS and a small HTTPS HEAD request; no study files are downloaded."""
    from urllib.parse import urlparse

    host = urlparse(url).hostname
    started = time.monotonic()
    try:
        if not host:
            raise ValueError("URL has no hostname")
        socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        request = urllib.request.Request(
            url,
            method="HEAD",
            headers={"User-Agent": "MEDUSA-RI4-preflight/1.0", "Accept": "*/*"},
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
        return {
            "ok": 200 <= int(status) < 400,
            "host": host,
            "http_status": int(status),
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
    except urllib.error.HTTPError as exc:
        # HEAD may be disallowed by a server; DNS/TLS succeeded, so report as
        # reachable but require the real workflow to verify GET access.
        return {
            "ok": exc.code in {400, 403, 405, 501},
            "host": host,
            "http_status": exc.code,
            "note": "Server rejected HEAD; DNS/TLS reached. Actual GET is not proven.",
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
    except Exception as exc:
        return {
            "ok": False,
            "host": host,
            "error_type": type(exc).__name__,
            "error": str(exc),
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }


def probe_command(name: str, version_args: tuple[str, ...] = ("--version",)) -> dict:
    resolved = shutil.which(name)
    if not resolved:
        return {"available": False, "command": name}
    try:
        result = subprocess.run(
            [resolved, *version_args], capture_output=True, text=True,
            timeout=12, check=False,
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        return {
            "available": result.returncode == 0,
            "command": name,
            "path": resolved,
            "returncode": result.returncode,
            "version_output": output.strip()[:1200],
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "available": False,
            "command": name,
            "path": resolved,
            "error": str(exc),
        }


def probe_r_packages() -> dict:
    rscript = shutil.which("Rscript")
    if not rscript:
        return {"available": False, "packages": {}, "error": "Rscript not found"}
    expression = (
        'pkgs <- c("tximport", "DESeq2", "jsonlite"); '
        'for (p in pkgs) { '
        'v <- if (requireNamespace(p, quietly=TRUE)) as.character(packageVersion(p)) else "MISSING"; '
        'cat(p, "=", v, "\\n", sep="") }'
    )
    try:
        result = subprocess.run(
            [rscript, "-e", expression], capture_output=True, text=True,
            timeout=30, check=False,
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        packages = {}
        for line in (result.stdout or "").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                packages[key.strip()] = value.strip()
        return {
            "available": result.returncode == 0,
            "path": rscript,
            "returncode": result.returncode,
            "packages": packages,
            "output": output.strip()[:2000],
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "path": rscript, "packages": {}, "error": str(exc)}


def build_report(
    *, phase: str = "full", workdir: Path, min_free_gb: float = 15.0,
    check_network: bool = True, network_checker: Callable[[str], dict] = check_https,
) -> dict:
    if phase not in {"metadata", "processed", "full"}:
        raise ValueError("phase must be metadata, processed, or full")
    workdir = workdir.expanduser().resolve()
    anchor = resolve_existing_path(workdir)
    disk = shutil.disk_usage(anchor)
    available_memory = read_memory_bytes()
    cpu_count = os.cpu_count() or 1

    tools = {
        "salmon": probe_command("salmon"),
        "fastqc": probe_command("fastqc"),
        "multiqc": probe_command("multiqc"),
        "Rscript": probe_command("Rscript", ("--version",)),
        "fasterq_dump": probe_command("fasterq-dump"),
    }
    r_packages = probe_r_packages()

    network = {}
    if check_network:
        targets = dict(NETWORK_TARGETS)
        if phase == "metadata":
            targets = {k: v for k, v in targets.items() if k in {"NCBI_GEO", "ENA"}}
        elif phase == "processed":
            targets = {k: v for k, v in targets.items() if k in {"NCBI_GEO", "ENA", "ENSEMBL", "PMC"}}
        for key, url in targets.items():
            network[key] = network_checker(url)

    blockers: list[str] = []
    warnings: list[str] = []
    python_ok = sys.version_info >= REQUIRED_PYTHON
    if not python_ok:
        blockers.append("Python 3.11 or later is required by the MEDUSA RI4 workflow.")

    disk_ok = disk.free >= int(min_free_gb * 1024**3)
    if not disk_ok:
        blockers.append(
            f"Insufficient free space: {disk.free / 1024**3:.1f} GiB available; "
            f"at least {min_free_gb:.1f} GiB required before planning FASTQ downloads."
        )
    else:
        warnings.append(
            "The FASTQ download command performs a second, exact space check after ENA run metadata is resolved."
        )

    if available_memory is None:
        warnings.append("Available RAM could not be measured; keep analysis threads conservative.")
    elif available_memory < 4 * 1024**3:
        blockers.append("Less than 4 GiB RAM is available; do not start FASTQ quantification.")
    elif available_memory < 8 * 1024**3:
        warnings.append("Less than 8 GiB RAM is available; use one thread and process runs sequentially.")

    required_network = {"NCBI_GEO", "ENA"} if phase == "metadata" else set(NETWORK_TARGETS)
    if check_network:
        for name in sorted(required_network):
            result = network.get(name)
            if not result or not result.get("ok"):
                blockers.append(f"Network endpoint unavailable: {name}.")
    else:
        warnings.append("Network checks were skipped; downloads cannot be considered ready.")
        blockers.append("Required network endpoints were not checked; readiness cannot be granted.")

    if phase == "full":
        for tool_name in ("salmon", "fastqc", "Rscript"):
            if not tools[tool_name].get("available"):
                blockers.append(f"Required external tool is missing or not executable: {tool_name}.")
        if tools["multiqc"].get("available") is False:
            warnings.append("MultiQC is optional; per-sample FastQC reports can still be reviewed.")
        if not r_packages.get("available"):
            blockers.append("Rscript or required R package inspection failed.")
        else:
            for package, expected in HISTORICAL_R_PACKAGES.items():
                observed = r_packages.get("packages", {}).get(package)
                if observed != expected:
                    blockers.append(
                        f"Historical-strict package mismatch: {package} expected {expected}, got {observed or 'unknown'}."
                    )
        salmon_text = tools["salmon"].get("version_output", "")
        if tools["salmon"].get("available") and HISTORICAL["salmon"] not in salmon_text:
            blockers.append(
                f"Historical-strict Salmon mismatch: expected {HISTORICAL['salmon']}; inspect salmon --version."
            )

    if available_memory is not None:
        total_gib = available_memory / 1024**3
        recommended_threads = 1 if total_gib < 8 else (2 if total_gib < 20 else min(4, cpu_count))
    else:
        recommended_threads = min(2, cpu_count)

    return {
        "report_version": "1.0",
        "workflow": "MEDUSA V4.93.0-RI4 / GSE134986",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "phase": phase,
        "status": "blocked" if blockers else "ready_for_next_stage",
        "python": {
            "version": platform.python_version(),
            "executable": sys.executable,
            "required_minimum": "3.11",
            "ok": python_ok,
        },
        "host": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "cpu_count": cpu_count,
            "available_memory_bytes": available_memory,
            "recommended_threads": recommended_threads,
        },
        "storage": {
            "workdir": str(workdir),
            "checked_existing_path": str(anchor),
            "free_bytes": disk.free,
            "free_gib": round(disk.free / 1024**3, 2),
            "minimum_free_gib": min_free_gb,
            "ok": disk_ok,
        },
        "tools": tools,
        "r_packages": r_packages,
        "network": network,
        "historical_versions_required": HISTORICAL,
        "blockers": blockers,
        "warnings": warnings,
        "important_boundary": (
            "A ready preflight verifies environment readiness only. It does not verify biological data, "
            "complete sample reconciliation, successful quantification, reproducibility, or biological validity."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Preflight the MEDUSA GSE134986 workflow without downloading study data.")
    parser.add_argument("--phase", choices=["metadata", "processed", "full"], default="full")
    parser.add_argument("--workdir", default="data/GSE134986")
    parser.add_argument("--min-free-gb", type=float, default=15.0)
    parser.add_argument("--skip-network", action="store_true")
    parser.add_argument("--json-out", default=None)
    args = parser.parse_args()

    report = build_report(
        phase=args.phase,
        workdir=Path(args.workdir),
        min_free_gb=args.min_free_gb,
        check_network=not args.skip_network,
    )
    encoded = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.json_out:
        output = Path(args.json_out).expanduser().resolve()
    else:
        output = Path(args.workdir).expanduser().resolve() / "logs" / "environment_preflight.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".part")
    temporary.write_text(encoded, encoding="utf-8")
    os.replace(temporary, output)
    print(encoded, end="")
    print(f"Report saved: {output}", file=sys.stderr)
    return 0 if report["status"] == "ready_for_next_stage" else 2


if __name__ == "__main__":
    raise SystemExit(main())
