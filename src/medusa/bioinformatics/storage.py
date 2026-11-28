"""Content-addressed, permission-restricted artifact persistence for multi-omics bioinformatics analyses."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

MAX_MANIFEST_BYTES = 10 * 1024 * 1024
MAX_MATRIX_BYTES = 100 * 1024 * 1024

ALLOWED_ARTIFACT_NAMES: dict[str, str] = {
    "sample_manifest": "sample_manifest.csv",
    "quant_matrix": "quant_matrix.csv",
    "cell_manifest": "cell_manifest.csv",
    "counts_matrix": "counts_matrix.csv",
    "derived_pseudobulk_counts": "derived_pseudobulk_counts.csv",
    "variant_table": "variant_table.csv",
    "derived_gene_burden": "derived_gene_burden.csv",
    "region_matrix": "region_matrix.csv",
    "spatial_manifest": "spatial_manifest.csv",
    "spot_counts": "spot_counts.csv",
    "derived_spatial_pseudobulk_counts": "derived_spatial_pseudobulk_counts.csv",
}

DERIVED_ARTIFACT_ROLES: frozenset[str] = frozenset(
    {
        "derived_pseudobulk_counts",
        "derived_gene_burden",
        "derived_spatial_pseudobulk_counts",
    }
)


def storage_root() -> Path:
    return Path(os.getenv("MEDUSA_BIOINFORMATICS_STORAGE", "var/bioinformatics")).resolve()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def persist_artifacts(analysis_id: str, artifacts: dict[str, bytes | None]) -> dict[str, Any]:
    root = storage_root()
    target_dir = root / analysis_id
    target_dir.mkdir(parents=True, exist_ok=False)
    manifest: dict[str, Any] = {}
    try:
        for key, payload in artifacts.items():
            if payload is None:
                continue
            if key not in ALLOWED_ARTIFACT_NAMES:
                raise ValueError(f"Unsupported multi-omics artifact key: {key}")
            filename = ALLOWED_ARTIFACT_NAMES[key]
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
    checks: dict[str, Any] = {}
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
        digest = sha256_bytes(path.read_bytes())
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
    """Only used to roll back a failed database commit before a record is persisted."""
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

