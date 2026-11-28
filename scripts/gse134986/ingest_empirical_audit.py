#!/usr/bin/env python3
"""Ingest the GSE134986 multi-contrast bundle and persist paired MQC-mtUPR-ISR audits."""

from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any
import zipfile

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))


PERTURBATION_PROBE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "perturbation": "OMA1_KD",
        "baseline_contrast_id": "control_oligomycin_vs_untreated",
        "perturbed_contrast_id": "oma1_kd_oligomycin_vs_untreated",
        "interaction_contrast_id": "factorial_interaction_OMA1_KD",
        "modifiers": {
            "stress_to_isr_scale": 0.15,
            "isr_activation_scale": 0.25,
            "mtupr_activation_scale": 0.65,
            "damage_to_import_scale": 0.30,
        },
        "condition_label": "OMA1 knockdown oligomycin pathway-attenuation probe (synthetic uncalibrated)",
    },
    {
        "perturbation": "DELE1_KD",
        "baseline_contrast_id": "control_oligomycin_vs_untreated",
        "perturbed_contrast_id": "dele1_kd_oligomycin_vs_untreated",
        "interaction_contrast_id": "factorial_interaction_DELE1_KD",
        "modifiers": {
            "stress_to_isr_scale": 0.20,
            "isr_activation_scale": 0.25,
            "mtupr_activation_scale": 0.60,
            "damage_to_import_scale": 0.45,
        },
        "condition_label": "DELE1 knockdown oligomycin pathway-attenuation probe (synthetic uncalibrated)",
    },
    {
        "perturbation": "HRI_KD",
        "baseline_contrast_id": "control_oligomycin_vs_untreated",
        "perturbed_contrast_id": "hri_kd_oligomycin_vs_untreated",
        "interaction_contrast_id": "factorial_interaction_HRI_KD",
        "modifiers": {
            "stress_to_isr_scale": 0.25,
            "isr_activation_scale": 0.20,
            "mtupr_activation_scale": 0.70,
            "damage_to_import_scale": 0.85,
        },
        "condition_label": "HRI knockdown oligomycin pathway-attenuation probe (synthetic uncalibrated)",
    },
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_bundle_zip(bundle_zip: Path) -> dict[str, bytes]:
    if not bundle_zip.is_file():
        raise FileNotFoundError(f"Multi-contrast RI5/RI6 bundle ZIP not found: {bundle_zip}")
    required = {
        "sample_manifest.csv",
        "expression_matrix.csv",
        "differential_results.csv",
        "gene_sets.gmt",
        "metadata.json",
    }
    extracted: dict[str, bytes] = {}
    with zipfile.ZipFile(bundle_zip, "r") as archive:
        for member in archive.namelist():
            extracted[member] = archive.read(member)
    missing = sorted(required - set(extracted))
    if missing:
        raise ValueError(f"Bundle ZIP {bundle_zip} is missing required members: {missing}")
    return extracted


def _init_isolated_sqlite_db(db_path: Path) -> None:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(ROOT),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def _run_probe_and_audit(
    client: Any,
    *,
    analysis_id: str,
    declared_contrasts: set[str],
    spec: dict[str, Any],
    fdr_threshold: float,
    include_uploaded_gene_sets: bool = False,
    confounder_contrast_id: str | None = None,
    basal_perturbation_contrast_id: str | None = None,
    audit_id_suffix: str = "",
) -> dict[str, Any]:
    pert = spec["perturbation"]
    probe_resp = client.post(
        "/biology/models/coupled-mqc-mtupr/perturbation-probe",
        json={
            "baseline_run_id": f"BIO-GSE134986-{pert}-BASE",
            "perturbed_run_id": f"BIO-GSE134986-{pert}-PERT",
            "perturbation_label": f"GSE134986_{pert}_oligomycin_probe",
            "data_scope": "synthetic_only",
            "context": {
                "species": "Homo sapiens",
                "tissue": "HEK293T cultured cell-line model",
                "cell_type": "HEK293T",
                "model_system": "synthetic_in_silico_coupled_ode",
                "condition": spec["condition_label"],
            },
            "inputs": {
                "environmental_stress": 0.80,
                "precursor_load": 0.45,
                "protein_synthesis_load": 0.40,
            },
            "modifiers": spec["modifiers"],
            "duration": 10.0,
            "dt": 0.01,
            "max_output_points": 201,
        },
    )
    if probe_resp.status_code != 201:
        raise RuntimeError(f"Perturbation probe failed for {pert}: {probe_resp.status_code} {probe_resp.text}")
    probe_body = probe_resp.json()

    interaction_id = (
        spec["interaction_contrast_id"]
        if spec["interaction_contrast_id"] in declared_contrasts
        else None
    )
    audit_id = f"TXA-GSE134986-{pert}{audit_id_suffix}"
    audit_payload: dict[str, Any] = {
        "audit_id": audit_id,
        "analysis_id": analysis_id,
        "baseline_contrast_id": spec["baseline_contrast_id"],
        "perturbed_contrast_id": spec["perturbed_contrast_id"],
        "baseline_run_id": probe_body["baseline_run_id"],
        "perturbed_run_id": probe_body["perturbed_run_id"],
        "fdr_threshold": fdr_threshold,
        "absolute_log2_fold_change_threshold": 0.0,
        "include_uploaded_gene_sets": include_uploaded_gene_sets,
    }
    if interaction_id is not None:
        audit_payload["interaction_contrast_id"] = interaction_id
    if confounder_contrast_id is not None and confounder_contrast_id in declared_contrasts:
        audit_payload["confounder_contrast_id"] = confounder_contrast_id
    if basal_perturbation_contrast_id is not None and basal_perturbation_contrast_id in declared_contrasts:
        audit_payload["basal_perturbation_contrast_id"] = basal_perturbation_contrast_id

    audit_resp = client.post("/biology/transcriptomics/audits", json=audit_payload)
    if audit_resp.status_code != 201:
        raise RuntimeError(f"Interpretive audit failed for {pert}: {audit_resp.status_code} {audit_resp.text}")
    audit_body = audit_resp.json()

    fetched_resp = client.get(f"/biology/transcriptomics/audits/{audit_id}")
    if fetched_resp.status_code != 200 or not fetched_resp.json().get("audit_digest_valid"):
        raise RuntimeError(f"Audit verification failed on reload for {audit_id}")

    report = audit_body["report"]
    return {
        "perturbation": pert,
        "audit_id": audit_id,
        "audit_digest": audit_body["audit_digest"],
        "audit_digest_valid": fetched_resp.json()["audit_digest_valid"],
        "baseline_run_id": probe_body["baseline_run_id"],
        "perturbed_run_id": probe_body["perturbed_run_id"],
        "baseline_contrast_id": spec["baseline_contrast_id"],
        "perturbed_contrast_id": spec["perturbed_contrast_id"],
        "interaction_contrast_id": interaction_id,
        "probe_state_deltas": probe_body["attenuation_summary"]["state_deltas"],
        "qualitative_proxy_checks": report["qualitative_proxy_checks"],
        "proxy_check_summary": report["proxy_check_summary"],
        "panel_classifications": {
            panel["signature_id"]: {
                "classification": panel.get("classification"),
                "directional_attenuation_fraction": panel.get("directional_attenuation_fraction"),
                "matched_gene_count": panel.get("matched_gene_count"),
            }
            for panel in report["attenuation_summary"].get("panels", [])
        },
        "calibration_gate": report["calibration_gate"],
    }


def ingest_empirical_audit(
    *,
    workdir: Path,
    bundle_zip: Path | None = None,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    fdr_threshold: float = 0.05,
    reset_db: bool = True,
) -> dict[str, Any]:
    """Import bundle_zip into an isolated SQLite/storage environment and persist RI6 interpretive audits."""
    work = workdir.resolve()
    ingest_root = (output_dir or (work / "api_ingest")).resolve()
    bundle_path = (bundle_zip or (work / "api_bundles" / "GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip")).resolve()
    summary_out = (report_path or (work / "reports" / "empirical_ri6_audit_summary.json")).resolve()

    bundle_files = _read_bundle_zip(bundle_path)
    metadata = json.loads(bundle_files["metadata.json"].decode("utf-8"))
    provenance = (
        json.loads(bundle_files["provenance_manifest.json"].decode("utf-8"))
        if "provenance_manifest.json" in bundle_files
        else {}
    )

    ingest_root.mkdir(parents=True, exist_ok=True)
    db_path = ingest_root / "medusa_empirical_ingest.sqlite"
    storage_dir = ingest_root / "transcriptomics_storage"
    if reset_db:
        if db_path.exists():
            db_path.unlink()
        if storage_dir.exists():
            shutil.rmtree(storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)

    _init_isolated_sqlite_db(db_path)

    prev_env = {
        k: os.environ.get(k)
        for k in ("DATABASE_URL", "MEDUSA_ALLOW_NON_SYNTHETIC_DATA", "MEDUSA_TRANSCRIPTOMICS_STORAGE")
    }
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ["MEDUSA_ALLOW_NON_SYNTHETIC_DATA"] = "true"
    os.environ["MEDUSA_TRANSCRIPTOMICS_STORAGE"] = str(storage_dir)

    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from medusa.api.main import app
    from medusa.database import build_engine, get_session
    from medusa.domain.research_services import seed_core_sources, seed_mechanisms
    from medusa.domain.services import seed_domains
    import medusa.domain.services as domain_services
    import medusa.transcriptomics.api as transcriptomics_api
    from medusa.security import Actor, get_current_actor

    local_engine = build_engine(f"sqlite:///{db_path}")
    LocalSession = sessionmaker(bind=local_engine, autoflush=False, expire_on_commit=False)

    with LocalSession() as seed_session:
        seed_domains(seed_session)
        seed_mechanisms(seed_session)
        seed_core_sources(seed_session)

    def override_get_session():
        session = LocalSession()
        try:
            yield session
        finally:
            session.close()

    prev_overrides = dict(app.dependency_overrides)
    prev_domain_settings = domain_services.settings
    prev_tx_settings = transcriptomics_api.settings
    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_current_actor] = lambda: Actor("ri6-empirical-workflow", "researcher")
    domain_services.settings = replace(prev_domain_settings, allow_non_synthetic_data=True)
    transcriptomics_api.settings = replace(prev_tx_settings, allow_non_synthetic_data=True)

    try:
        with TestClient(app) as client:
            dataset_id = metadata["dataset_id"]
            ds_resp = client.post(
                "/datasets",
                json={
                    "dataset_id": dataset_id,
                    "name": "GSE134986 HEK293T OMA1-DELE1-HRI RNA-seq",
                    "version": "1.0",
                    "source_type": "public_authorized",
                    "access_status": "approved",
                    "authorization_reference": "NCBI-GEO:GSE134986; BioProject:PRJNA557038; Guo et al., Nature 2020",
                    "license_reference": "Public GEO open-access deposition (DOI:10.1038/s41586-020-2078-2)",
                    "protocol_code": "MEDUSA-RI4-GSE134986-AP-v1",
                },
            )
            if ds_resp.status_code != 201:
                raise RuntimeError(f"Failed to register dataset {dataset_id}: {ds_resp.status_code} {ds_resp.text}")

            upload_resp = client.post(
                "/biology/transcriptomics/analyses",
                data={"metadata_json": json.dumps(metadata), "ora_all_contrasts": "true"},
                files={
                    "sample_manifest_file": ("sample_manifest.csv", bundle_files["sample_manifest.csv"], "text/csv"),
                    "expression_matrix_file": ("expression_matrix.csv", bundle_files["expression_matrix.csv"], "text/csv"),
                    "differential_results_file": ("differential_results.csv", bundle_files["differential_results.csv"], "text/csv"),
                    "gene_sets_file": ("gene_sets.gmt", bundle_files["gene_sets.gmt"], "text/plain"),
                },
            )
            if upload_resp.status_code != 201:
                raise RuntimeError(f"Transcriptomics upload failed: {upload_resp.status_code} {upload_resp.text}")
            analysis_body = upload_resp.json()
            analysis_id = analysis_body["analysis_id"]

            reloaded_analysis = client.get(f"/biology/transcriptomics/analyses/{analysis_id}")
            if reloaded_analysis.status_code != 200 or not reloaded_analysis.json().get("analysis_digest_valid"):
                raise RuntimeError(f"Transcriptomics analysis reload verification failed for {analysis_id}")

            declared_contrasts = {c["contrast_id"] for c in metadata.get("contrasts", [])}
            audits: list[dict[str, Any]] = []
            for spec in PERTURBATION_PROBE_SPECS:
                if spec["perturbed_contrast_id"] not in declared_contrasts:
                    continue
                audits.append(
                    _run_probe_and_audit(
                        client,
                        analysis_id=analysis_id,
                        declared_contrasts=declared_contrasts,
                        spec=spec,
                        fdr_threshold=fdr_threshold,
                    )
                )

            diff_results = analysis_body["results"].get("differential_report") or {}
            enrichment = analysis_body["results"].get("enrichment_report") or {}
            contrast_summaries = diff_results.get("contrasts") or []
            total_rows_by_contrast = (
                {
                    item["contrast_id"]: {
                        "rows_imported": item.get("rows_imported"),
                        "significant_gene_count": item.get("significant_gene_count_at_declared_threshold"),
                    }
                    for item in contrast_summaries
                    if isinstance(item, dict) and "contrast_id" in item
                }
                if isinstance(contrast_summaries, list)
                else {}
            )
            enrichment_contrasts = list(enrichment.get("contrasts_tested") or [])
            contrast_ora_results = enrichment.get("contrast_results") or {}
            first_ora = next(iter(contrast_ora_results.values()), {}) if isinstance(contrast_ora_results, dict) else {}
            enrichment_universe = enrichment.get("universe_gene_count") or first_ora.get("universe_gene_count")
            summary = {
                "schema": "medusa.gse134986.empirical_ri6_audit_summary.v1",
                "integration_release": "4.95.0-RI6",
                "bundle_zip": str(bundle_path),
                "bundle_sha256": _sha256_file(bundle_path),
                "isolated_sqlite_db": str(db_path),
                "isolated_storage_dir": str(storage_dir),
                "dataset_id": dataset_id,
                "analysis_id": analysis_id,
                "data_scope": analysis_body["data_scope"],
                "analysis_digest": analysis_body["analysis_digest"],
                "analysis_digest_valid": reloaded_analysis.json()["analysis_digest_valid"],
                "artifact_integrity_valid": reloaded_analysis.json()["artifact_integrity"]["valid"],
                "published_supplements_status": provenance.get("published_supplements_status"),
                "sample_count": analysis_body["qc_report"]["sample_count"],
                "contrast_count": len(declared_contrasts),
                "differential_summary": {
                    "total_rows": diff_results.get("total_rows"),
                    "gene_universe_mode": diff_results.get("gene_universe_mode"),
                    "unmatched_differential_gene_ids_count": diff_results.get("unmatched_differential_gene_ids_count"),
                    "outside_expression_matrix_rows_by_contrast": diff_results.get("outside_expression_matrix_rows_by_contrast"),
                    "expanded_ora_universe_symbol_count": diff_results.get("expanded_ora_universe_symbol_count"),
                    "contrast_import_summary": total_rows_by_contrast,
                },
                "enrichment_status": enrichment.get("status"),
                "enrichment_universe_gene_count": enrichment_universe,
                "enrichment_contrasts_evaluated": enrichment_contrasts,
                "audit_count": len(audits),
                "audits": audits,
                "scientific_scope": {
                    "statistics_computed_by_medusa": False,
                    "parameter_calibration_performed": False,
                    "mechanistic_validation_claimed": False,
                    "clinical_use_authorized": False,
                },
            }
            summary_out.parent.mkdir(parents=True, exist_ok=True)
            tmp_out = summary_out.with_suffix(".json.part")
            tmp_out.write_text(json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(tmp_out, summary_out)
            return summary
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)
        domain_services.settings = prev_domain_settings
        transcriptomics_api.settings = prev_tx_settings
        local_engine.dispose()
        for key, old_val in prev_env.items():
            if old_val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old_val


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest GSE134986 multi-contrast RI5/RI6 bundle into isolated local DB and record paired audits.")
    parser.add_argument("--workdir", type=Path, default=Path("data/GSE134986"))
    parser.add_argument("--bundle-zip", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--fdr", type=float, default=0.05)
    parser.add_argument("--no-reset", action="store_true")
    args = parser.parse_args(argv)

    result = ingest_empirical_audit(
        workdir=args.workdir,
        bundle_zip=args.bundle_zip,
        output_dir=args.output_dir,
        report_path=args.report,
        fdr_threshold=args.fdr,
        reset_db=not args.no_reset,
    )
    print(json.dumps({
        "analysis_id": result["analysis_id"],
        "analysis_digest_valid": result["analysis_digest_valid"],
        "artifact_integrity_valid": result["artifact_integrity_valid"],
        "contrast_count": result["contrast_count"],
        "audit_count": result["audit_count"],
        "audits": [
            {
                "perturbation": a["perturbation"],
                "audit_id": a["audit_id"],
                "audit_digest_valid": a["audit_digest_valid"],
                "proxy_check_summary": a["proxy_check_summary"],
            }
            for a in result["audits"]
        ],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
