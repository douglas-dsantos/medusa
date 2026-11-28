"""Read-only inspection of external R reference validation scripts and package pins."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class RScriptSpec:
    script_id: str
    title: str
    relative_path: str
    category: str
    env_key: str
    required_packages: dict[str, str]
    verified_note: str


SCRIPT_SPECS: tuple[RScriptSpec, ...] = (
    RScriptSpec(
        script_id="V4.26",
        title="Club-sandwich CR2 small-sample variance cross-check",
        relative_path="scripts/validate_cr2_clubsandwich_v426.R",
        category="evidence_synthesis",
        env_key="r_ref",
        required_packages={"clubSandwich": "0.7.0", "jsonlite": "*"},
        verified_note="Matches clubSandwich 0.7.0 CR2 covariance and Satterthwaite df within 1e-10 when installed locally.",
    ),
    RScriptSpec(
        script_id="V4.27",
        title="REML independence & compound-symmetry metafor::rma.mv cross-check",
        relative_path="scripts/validate_reml_metafor_v427.R",
        category="evidence_synthesis",
        env_key="r_ref",
        required_packages={"metafor": "5.2-1"},
        verified_note="Harville REML log-likelihood aligned by -0.5*log|X'X| matches metafor 5.2-1 within 2.8e-6 (tolerance 5e-3).",
    ),
    RScriptSpec(
        script_id="V4.28",
        title="Profile-likelihood curve & 95% CI metafor::rma.mv cross-check",
        relative_path="scripts/validate_profile_likelihood_metafor_v428.R",
        category="evidence_synthesis",
        env_key="r_ref",
        required_packages={"metafor": "5.2-1"},
        verified_note="Harville-aligned profile curve agrees to 3.6e-10 and inverted 95% CI endpoints agree to 2.2e-9.",
    ),
    RScriptSpec(
        script_id="V4.34",
        title="Predictive bootstrap & Edgington cross-check (pimeta + edgemeta)",
        relative_path="scripts/run_r_reference_crosscheck_v434.R",
        category="evidence_synthesis",
        env_key="r_ref",
        required_packages={"pimeta": "1.1.3", "edgemeta": "*", "jsonlite": "*"},
        verified_note="Cross-checks pimeta 1.1.3 + edgemeta 1.0 PCD-full against MEDUSA Python endpoints (verified within tolerance at high Monte Carlo draw counts).",
    ),
    RScriptSpec(
        script_id="V4.38",
        title="Predictive design validation (pimeta 1.1.3, cdmeta 1.1-1, metafor 5.2-1; B=25000)",
        relative_path="scripts/run_r_reference_validation_v438.R",
        category="evidence_synthesis",
        env_key="r_ref",
        required_packages={"pimeta": "1.1.3", "cdmeta": "1.1-1", "metafor": "5.2-1", "jsonlite": "*"},
        verified_note="Passes direct comparisons at B=25000 (Nagashima boot, HTS-DL, Partlett-Riley HK, metafor Riley PI).",
    ),
    RScriptSpec(
        script_id="V4.41",
        title="Sequential equivalence reference check (seqcomp 0.3.0)",
        relative_path="scripts/run_seqcomp_reference_v441.R",
        category="evidence_synthesis",
        env_key="r_ref",
        required_packages={"seqcomp": "0.3.0", "jsonlite": "*"},
        verified_note="Executes seqcomp 0.3.0::cs_asymptotic paired confidence sequences on synthetic checkpoint streams.",
    ),
    RScriptSpec(
        script_id="RI4-HIST",
        title="GSE134986 historical-strict DESeq2 1.20.0 + tximport 1.8.0 pipeline",
        relative_path="scripts/gse134986/run_deseq2.R",
        category="gse134986_rnaseq",
        env_key="ri4_historical",
        required_packages={"DESeq2": "1.20.0", "tximport": "1.8.0", "jsonlite": "*"},
        verified_note="Matches original Guo et al. 2020 R 3.5.1 / Bioconductor 3.7 environment pins.",
    ),
    RScriptSpec(
        script_id="RI4-MOD",
        title="GSE134986 modern-reanalysis DESeq2 1.50.2 + tximport 1.38.2 pipeline",
        relative_path="scripts/gse134986/run_deseq2.R",
        category="gse134986_rnaseq",
        env_key="ri4_modern",
        required_packages={"DESeq2": "1.50.2", "tximport": "1.38.2", "jsonlite": "*"},
        verified_note="Modern R 4.5.3 / DESeq2 1.50.2 reproduction compared against historical-strict (Spearman rho >= 0.999999985).",
    ),
)

_DEFAULT_ENV_CANDIDATES: dict[str, tuple[str, ...]] = {
    "r_ref": (
        os.environ.get("MEDUSA_R_REF_RSCRIPT", ""),
        str(Path.home() / ".local/share/mamba/envs/medusa-r-ref/bin/Rscript"),
    ),
    "ri4_historical": (
        os.environ.get("MEDUSA_RI4_HIST_RSCRIPT", ""),
        str(Path.home() / ".local/share/mamba/envs/medusa-ri4-historical/bin/Rscript"),
    ),
    "ri4_modern": (
        os.environ.get("MEDUSA_RI4_MOD_RSCRIPT", ""),
        str(Path.home() / ".local/share/mamba/envs/medusa-ri4-modern/bin/Rscript"),
    ),
}

_PROBE_EXPR = (
    'pkgs <- c("metafor","pimeta","cdmeta","jsonlite","clubSandwich","edgemeta","seqcomp","DESeq2","tximport"); '
    'vers <- vapply(pkgs, function(p) if (requireNamespace(p, quietly=TRUE)) as.character(packageVersion(p)) else "", ""); '
    'cat(paste(c(paste0("R=", as.character(getRversion())), paste0(names(vers), "=", vers)), collapse="\\n"))'
)


def _normalize_r_ver(version: str) -> str:
    return version.strip().replace("-", ".")


def _resolve_rscript_executable(env_key: str) -> str | None:
    for candidate in _DEFAULT_ENV_CANDIDATES.get(env_key, ()):
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return shutil.which("Rscript")


@lru_cache(maxsize=8)
def _probe_r_environment(rscript_path: str) -> dict[str, Any]:
    """Run a bounded read-only R package version query on an executable Rscript path."""
    try:
        proc = subprocess.run(
            [rscript_path, "--vanilla", "-e", _PROBE_EXPR],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"available": False, "path": rscript_path, "error": str(exc), "r_version": None, "packages": {}}
    if proc.returncode != 0:
        return {
            "available": False,
            "path": rscript_path,
            "error": (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:300],
            "r_version": None,
            "packages": {},
        }
    r_version: str | None = None
    packages: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if k == "R":
            r_version = v or None
        elif v:
            packages[k] = v
    return {
        "available": True,
        "path": rscript_path,
        "r_version": r_version,
        "packages": packages,
        "error": None,
    }


def collect_r_reference_checks(*, repo_root: Path | None = None) -> dict[str, Any]:
    """Inspect external R reference validation script readiness without running remote downloads."""
    root = (repo_root or REPO_ROOT).resolve()
    environments: dict[str, dict[str, Any]] = {}
    for env_key in _DEFAULT_ENV_CANDIDATES:
        exe = _resolve_rscript_executable(env_key)
        environments[env_key] = _probe_r_environment(exe) if exe else {
            "available": False,
            "path": None,
            "r_version": None,
            "packages": {},
            "error": "Rscript executable not detected in PATH or local mamba envs.",
        }

    scripts: list[dict[str, Any]] = []
    counts = {"ready_or_verified": 0, "blocked_missing_packages": 0, "r_unavailable": 0}
    for spec in SCRIPT_SPECS:
        env_info = environments[spec.env_key]
        script_path = root / spec.relative_path
        installed = env_info.get("packages", {})
        missing: list[str] = []
        mismatched: list[str] = []
        for pkg, expected in spec.required_packages.items():
            obs = installed.get(pkg)
            if not obs:
                missing.append(pkg)
            elif expected != "*" and _normalize_r_ver(obs) != _normalize_r_ver(expected):
                mismatched.append(f"{pkg} expected {expected}, found {obs}")

        if not env_info["available"]:
            status = "r_unavailable"
        elif missing or mismatched:
            status = "blocked_missing_packages"
        elif not script_path.is_file():
            status = "script_missing"
        else:
            status = "ready_or_verified"
        if status in counts:
            counts[status] += 1

        scripts.append({
            "script_id": spec.script_id,
            "title": spec.title,
            "relative_path": spec.relative_path,
            "script_exists": script_path.is_file(),
            "category": spec.category,
            "env_key": spec.env_key,
            "rscript_available": bool(env_info["available"]),
            "r_version": env_info.get("r_version"),
            "required_packages": dict(spec.required_packages),
            "installed_packages": {k: installed[k] for k in spec.required_packages if k in installed},
            "missing_packages": missing,
            "version_mismatches": mismatched,
            "status": status,
            "note": spec.verified_note,
        })

    v437_path = root / "results" / "v437_external_reference_status.json"
    v437_status = json.loads(v437_path.read_text(encoding="utf-8")) if v437_path.is_file() else None

    return {
        "schema": "medusa.r-reference-checks-summary.v1",
        "summary": {
            "total_scripts": len(scripts),
            **counts,
        },
        "environments": environments,
        "scripts": scripts,
        "v437_external_reference_status": v437_status,
        "v437_historical_snapshot_note": (
            "Static release-time snapshot from results/v437_external_reference_status.json; "
            "live local R environment readiness is reported in summary and scripts above."
        ),
        "synthetic_only": True,
        "clinical_use_authorized": False,
        "production_pooling_authorized": False,
    }

