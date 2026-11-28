"""Execute the seven V3.3.0 engines against the synthetic demo cohort."""
from sqlalchemy import select

from medusa.database import SessionLocal
from medusa.domain.models import Measurement, IntelligenceReport
from medusa.domain.schemas import IntelligenceRunCreate
from medusa.intelligence.services import create_intelligence_report

DATASET_ID = "DATASET-INTEL-SYN-001"


def main():
    with SessionLocal() as db:
        all_rows = db.scalars(
            select(Measurement).where(Measurement.dataset_id == DATASET_ID)
        ).all()
        if not all_rows:
            raise SystemExit("Run scripts/seed_intelligence_demo.py first.")

        definitions = [
            ("age", {"age_variable_code": "SYN_AGE_YEARS", "target_variable_codes": ["SYN_ORGAN_FEATURE"]}, {"SYN_AGE_YEARS", "SYN_ORGAN_FEATURE"}),
            ("molecular", {}, {"SYN_MOL_A"}),
            ("cell", {"composition_variable_codes": ["SYN_CELL_A", "SYN_CELL_B"], "composition_total": 1}, {"SYN_CELL_A", "SYN_CELL_B"}),
            ("tissue", {}, {"SYN_TISSUE_X"}),
            ("organ", {"domain_id": "DOM-001"}, None),
            ("network", {"variable_codes": ["SYN_NET_A", "SYN_NET_B"]}, {"SYN_NET_A", "SYN_NET_B"}),
            ("longitudinal", {"variable_codes": ["SYN_TISSUE_X"], "minimum_distinct_timepoints": 3, "bootstrap_replicates": 500, "bootstrap_seed": 2026}, {"SYN_TISSUE_X"}),
            ("causal", {"dag": {
                "nodes": ["synthetic_exposure", "synthetic_confounder", "synthetic_outcome"],
                "edges": [
                    {"source": "synthetic_exposure", "target": "synthetic_outcome"},
                    {"source": "synthetic_confounder", "target": "synthetic_exposure"},
                    {"source": "synthetic_confounder", "target": "synthetic_outcome"},
                ],
                "exposure": "synthetic_exposure",
                "outcome": "synthetic_outcome",
                "prespecified_confounders": ["synthetic_confounder"],
                "temporal_order_documented": True,
                "adjustment_strategy": "Synthetic example: prespecified covariate adjustment",
                "identification_assumptions": ["Synthetic illustration only; assumptions are not empirically verified"],
                "study_design": "Synthetic cross-sectional software fixture",
                "selection_and_missingness_plan": "No missingness by construction",
                "measurement_validity": "Synthetic variables only",
            }}, {"SYN_NET_A", "SYN_NET_B"}),
        ]

        for engine, parameters, selected_codes in definitions:
            if selected_codes is None:
                rows = all_rows
            else:
                rows = [row for row in all_rows if row.variable_code in selected_codes]
            run_id = f"INTEL-DEMO-{engine.upper()}-001"
            if db.get(IntelligenceReport, run_id):
                print(f"{engine:10s} already exists; skipped")
                continue
            payload = IntelligenceRunCreate(
                run_id=run_id,
                engine_name=engine,
                dataset_id=DATASET_ID,
                measurement_ids=[row.measurement_id for row in rows],
                parameters=parameters,
            )
            report = create_intelligence_report(
                db, payload, actor_id="medusa-synthetic-demo-runner"
            )
            print(f"{engine:10s} status={report.run_status:18s} report_digest={report.report_digest}")

        print("\nEight engine reports created. All input values are synthetic software fixtures.")
        print("No biological-age estimate, clinical interpretation, or causal effect was generated.")


if __name__ == "__main__":
    main()
