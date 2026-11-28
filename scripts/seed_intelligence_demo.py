"""Create a fully synthetic cohort to exercise the seven V3.3.0 engines.

All labels and values are invented test fixtures, not physiological reference values.
"""
from datetime import datetime, timedelta, timezone

from medusa.database import SessionLocal
from medusa.domain.models import Dataset
from medusa.domain.schemas import DatasetCreate, MethodCreate, SubjectCreate, VariableCreate, MeasurementCreate
from medusa.domain.services import create_dataset, create_method, create_subject, create_variable, create_measurement

DATASET_ID = "DATASET-INTEL-SYN-001"
METHOD_ID = "METHOD-INTEL-SYN-001"
BASE_DATE = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

VARIABLES = [
    ("SYN_AGE_YEARS", "Synthetic chronological age", "year", "organism", "Age-engine software fixture."),
    ("SYN_ORGAN_FEATURE", "Synthetic organ feature", "arbitrary_unit", "organ", "Age/network engine software fixture."),
    ("SYN_MOL_A", "Synthetic molecular feature A", "arbitrary_unit", "molecular", "Molecular engine software fixture."),
    ("SYN_CELL_A", "Synthetic cell fraction A", "fraction", "cellular", "Cell composition arithmetic fixture."),
    ("SYN_CELL_B", "Synthetic cell fraction B", "fraction", "cellular", "Cell composition arithmetic fixture."),
    ("SYN_TISSUE_X", "Synthetic tissue feature X", "arbitrary_unit", "tissue", "Tissue trend software fixture."),
    ("SYN_NET_A", "Synthetic network feature A", "arbitrary_unit", "organ", "Network engine software fixture."),
    ("SYN_NET_B", "Synthetic network feature B", "arbitrary_unit", "system", "Network engine software fixture."),
]


def main():
    with SessionLocal() as db:
        if db.get(Dataset, DATASET_ID):
            print(f"{DATASET_ID} already exists; no changes made.")
            return
        create_dataset(db, DatasetCreate(
            dataset_id=DATASET_ID,
            name="MEDUSA V3.3.0 fully synthetic engineering cohort",
            version="1.0.0",
            source_type="synthetic",
            access_status="approved",
        ), actor_id="medusa-synthetic-seed")
        create_method(db, MethodCreate(
            method_id=METHOD_ID,
            name="Deterministic synthetic generator",
            method_type="software_fixture",
            description="Invented values for API and engine testing only; not an assay.",
        ), actor_id="medusa-synthetic-seed")
        for code, name, unit, scale, context in VARIABLES:
            create_variable(db, VariableCreate(
                variable_code=code,
                domain_id="DOM-001",
                display_name=name,
                canonical_unit=unit,
                allowed_units=[unit],
                context_of_use=context,
                biological_scale=scale,
                is_demo_only=True,
            ), actor_id="medusa-synthetic-seed")

        for i in range(12):
            subject_id = f"SUBJ-INTEL-SYN-{i + 1:03d}"
            create_subject(db, SubjectCreate(
                subject_id=subject_id,
                dataset_id=DATASET_ID,
                pseudonymization_method="synthetic",
            ), actor_id="medusa-synthetic-seed")
            age = 30.0 + i * 3.0
            # Cross-sectional fixture used by Age Engine.
            cross_section = {
                "SYN_AGE_YEARS": age,
                "SYN_ORGAN_FEATURE": 10.0 + i * 1.7,
                "SYN_MOL_A": 2.0 + (i % 5) * 0.4,
                "SYN_CELL_A": 0.35 + i * 0.01,
                "SYN_CELL_B": 0.65 - i * 0.01,
                "SYN_NET_A": float(i + 1),
                "SYN_NET_B": float((i + 1) * 2 + (i % 3)),
            }
            for code, value in cross_section.items():
                unit = next(x[2] for x in VARIABLES if x[0] == code)
                create_measurement(db, MeasurementCreate(
                    measurement_id=f"MEA-INTEL-{code}-{i + 1:03d}",
                    subject_id=subject_id,
                    dataset_id=DATASET_ID,
                    domain_id="DOM-001",
                    variable_code=code,
                    value=value,
                    unit=unit,
                    observed_at=BASE_DATE,
                    method_id=METHOD_ID,
                    provenance="observed",
                    quality_status="valid",
                ), actor_id="medusa-synthetic-seed")
            # Three repeated time points for the descriptive tissue trend engine.
            for time_index, value in enumerate((4.0 + i * 0.1, 4.5 + i * 0.1, 5.0 + i * 0.1)):
                create_measurement(db, MeasurementCreate(
                    measurement_id=f"MEA-INTEL-TISSUE-{i + 1:03d}-{time_index + 1}",
                    subject_id=subject_id,
                    dataset_id=DATASET_ID,
                    domain_id="DOM-001",
                    variable_code="SYN_TISSUE_X",
                    value=value,
                    unit="arbitrary_unit",
                    observed_at=BASE_DATE + timedelta(days=30 * time_index),
                    method_id=METHOD_ID,
                    provenance="observed",
                    quality_status="valid",
                ), actor_id="medusa-synthetic-seed")
    print(f"Created {DATASET_ID} with 12 synthetic subjects and 120 measurements.")
    print("These values are not biological measurements or clinical reference ranges.")


if __name__ == "__main__":
    main()
