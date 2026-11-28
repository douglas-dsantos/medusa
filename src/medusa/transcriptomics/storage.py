from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from medusa.transcriptomics.pipeline import sha256_bytes

MAX_EXPRESSION_BYTES = 100 * 1024 * 1024
MAX_SAMPLE_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_DIFFERENTIAL_BYTES = 30 * 1024 * 1024
MAX_GENE_SETS_BYTES = 10 * 1024 * 1024


def storage_root() -> Path:
    return Path(os.getenv("MEDUSA_TRANSCRIPTOMICS_STORAGE", "var/transcriptomics")).resolve()


def persist_artifacts(analysis_id: str, artifacts: dict[str, bytes | None]) -> dict[str, Any]:
    root = storage_root()
    target_dir = root / analysis_id
    target_dir.mkdir(parents=True, exist_ok=False)
    manifest: dict[str, Any] = {}
    fixed_names = {
        "sample_manifest": "sample_manifest.csv",
        "expression_matrix": "expression_matrix.csv",
        "differential_results": "differential_results.csv",
        "gene_sets": "gene_sets.gmt",
    }
    try:
        for key, payload in artifacts.items():
            if payload is None:
                continue
            filename = fixed_names[key]
            path = target_dir / filename
            with path.open("xb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            manifest[key] = {
                "relative_path": f"{analysis_id}/{filename}",
                "size_bytes": len(payload),
                "sha256": sha256_bytes(payload),
            }
        return manifest
    except Exception:
        for child in target_dir.glob("*"):
            try:
                child.unlink()
            except OSError:
                pass
        try:
            target_dir.rmdir()
        except OSError:
            pass
        raise


def verify_artifacts(manifest: dict[str, Any]) -> dict[str, Any]:
    root = storage_root()
    checks = {}
    for key, item in manifest.items():
        relative = Path(item["relative_path"])
        if relative.is_absolute() or ".." in relative.parts:
            checks[key] = {"exists": False, "digest_valid": False, "error": "unsafe relative path"}
            continue
        path = (root / relative).resolve()
        if root not in path.parents:
            checks[key] = {"exists": False, "digest_valid": False, "error": "path escaped storage root"}
            continue
        if not path.is_file():
            checks[key] = {"exists": False, "digest_valid": False}
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        checks[key] = {
            "exists": True,
            "digest_valid": digest == item.get("sha256"),
            "size_bytes": path.stat().st_size,
            "sha256": digest,
        }
    return {
        "valid": bool(checks) and all(x.get("exists") and x.get("digest_valid") for x in checks.values()),
        "items": checks,
    }


def delete_artifacts(analysis_id: str) -> None:
    """Only used to roll back a failed database commit before a record is created."""
    target_dir = storage_root() / analysis_id
    if not target_dir.exists() or target_dir.is_symlink():
        return
    for child in target_dir.iterdir():
        if child.is_file() and not child.is_symlink():
            child.unlink()
    try:
        target_dir.rmdir()
    except OSError:
        pass
