from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

EXPECTED = {
    "pathway_topology", "nutrient_sensing", "senescence_pattern", "bioenergetics_ocr",
    "mitochondrial_balance", "proteostasis", "sasp_profile",
    "extracellular_vesicle_transfer", "interorgan_communication", "biological_review_gate",
}


def main() -> int:
    from medusa.api.main import app
    from medusa.domain.models import BiologicalModuleRun, BiologicalRunLink
    from medusa.biology.api import MODULES
    from medusa.biology.integrated.registry import model_catalog

    paths = set(app.openapi()["paths"].keys())
    required_paths = {
        "/biology/modules", "/biology/pathways/validate", "/biology/nutrient-sensing/interpret",
        "/biology/senescence/evaluate", "/biology/bioenergetics/ocr", "/biology/bioenergetics/redox",
        "/biology/mitochondria/simulate", "/biology/proteostasis/summarize", "/biology/sasp/describe",
        "/biology/extracellular-vesicles/review", "/biology/interorgan/routes",
        "/biology/review-gate/assess", "/biology/runs", "/biology/runs/{run_id}",
        "/biology/integrated-models", "/biology/models/coupled-mqc-mtupr/simulate",
        "/biology/runs/{run_id}/lineage",
    }
    actual_modules = {item["module_code"] for item in MODULES}
    migration = ROOT / "alembic/versions/0040_biological_module_runs.py"
    lineage_migration = ROOT / "alembic/versions/0041_integrated_biological_model_links.py"
    model_versions = model_catalog()
    report = {
        "integration_release": "4.93.0-RI2",
        "core_version_preserved": app.version == "4.63.0",
        "biological_module_count": len(MODULES),
        "all_expected_modules_registered": actual_modules == EXPECTED,
        "all_required_routes_mounted": required_paths.issubset(paths),
        "persistence_table_registered": BiologicalModuleRun.__tablename__ == "biological_module_runs",
        "lineage_table_registered": BiologicalRunLink.__tablename__ == "biological_run_links",
        "integrated_model_count": len(model_versions),
        "integrated_models_experimental": all(x["validation_status"] == "experimental" for x in model_versions),
        "migration_present": migration.exists() and lineage_migration.exists(),
        "clinical_use_authorized": False,
        "data_scope": "synthetic_only",
    }
    report["passed"] = all([
        report["core_version_preserved"], report["biological_module_count"] == 10,
        report["all_expected_modules_registered"], report["all_required_routes_mounted"],
        report["persistence_table_registered"], report["lineage_table_registered"],
        report["integrated_model_count"] == 3, report["integrated_models_experimental"],
        report["migration_present"],
    ])
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
