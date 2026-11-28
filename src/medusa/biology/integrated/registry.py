from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from medusa.domain.models import ModelVersion
from medusa.domain.services import add_audit

from .coupled import ENGINE_VERSION

ROOT = Path(__file__).resolve().parent

MODEL_SPECS: tuple[dict[str, Any], ...] = (
    {
        "model_version_id": "MEDUSA-BIO-MQC-1.0.0",
        "model_name": "MEDUSA Mitochondrial Quality Control (MQC)",
        "version": ENGINE_VERSION,
        "purpose": "Dimensionless research representation of mitochondrial biogenesis, damage, repair, mitophagy and dynamics.",
        "source_files": ("coupled.py",),
    },
    {
        "model_version_id": "MEDUSA-BIO-MTUPR-ISR-1.0.0",
        "model_name": "MEDUSA Mammalian mtUPR/ISR conceptual response",
        "version": ENGINE_VERSION,
        "purpose": "Dimensionless research representation of import stress, proteotoxic burden, ISR, mtUPR and translational/proteostasis responses.",
        "source_files": ("coupled.py",),
    },
    {
        "model_version_id": "MEDUSA-BIO-MQC-MTUPR-ISR-1.0.0",
        "model_name": "MEDUSA Coupled MQC–mtUPR/ISR model",
        "version": ENGINE_VERSION,
        "purpose": "Coupled hypothesis model linking mitochondrial quality control to import-gated stress signaling and proteostasis.",
        "source_files": ("coupled.py", "__init__.py"),
    },
)


def model_spec_digest(spec: dict[str, Any]) -> str:
    h = hashlib.sha256()
    for filename in sorted(spec["source_files"]):
        path = ROOT / filename
        h.update(filename.encode("utf-8"))
        h.update(b"\0")
        h.update(path.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def model_catalog() -> list[dict[str, Any]]:
    result = []
    for spec in MODEL_SPECS:
        result.append({
            "model_version_id": spec["model_version_id"],
            "model_name": spec["model_name"],
            "version": spec["version"],
            "purpose": spec["purpose"],
            "validation_status": "experimental",
            "code_digest": model_spec_digest(spec),
            "data_scope": "synthetic_only",
            "interpretation": "research hypothesis; not calibrated or validated against biological experiments",
        })
    return result


def ensure_model_versions(db: Session, *, actor_id: str) -> list[str]:
    ids: list[str] = []
    for spec in MODEL_SPECS:
        model_id = spec["model_version_id"]
        digest = model_spec_digest(spec)
        record = db.get(ModelVersion, model_id)
        if record is None:
            record = ModelVersion(
                model_version_id=model_id,
                model_name=spec["model_name"],
                version=spec["version"],
                purpose=spec["purpose"],
                validation_status="experimental",
                code_digest=digest,
                training_dataset_id=None,
            )
            db.add(record)
            add_audit(
                db,
                action="biological_model.registered",
                resource_type="model_version",
                resource_id=model_id,
                reason="Integrated research model registered as experimental",
                actor_id=actor_id,
                details={"code_digest": digest, "data_scope": "synthetic_only"},
            )
        elif record.code_digest != digest:
            # Immutable version IDs must not silently point to changed source.
            raise ValueError(f"registered model version {model_id} has a different source digest")
        ids.append(model_id)
    db.flush()
    return ids
