"""Create a synthetic-only demo catalog in an already migrated database."""
from medusa.database import SessionLocal
from medusa.domain.schemas import (
    DatasetCreate, MethodCreate, SubjectCreate, VariableCreate
)
from medusa.domain.services import (
    create_dataset, create_method, create_subject, create_variable
)


def main():
    with SessionLocal() as db:
        create_dataset(db, DatasetCreate(
            dataset_id="DATASET-SYN-001",
            name="Synthetic validation cohort",
            version="1.0",
            source_type="synthetic",
            access_status="approved",
        ), actor_id="medusa-demo-seed")
        create_subject(db, SubjectCreate(
            subject_id="SUBJ-SYN-001",
            dataset_id="DATASET-SYN-001",
            pseudonymization_method="synthetic",
        ), actor_id="medusa-demo-seed")
        create_method(db, MethodCreate(
            method_id="METHOD-SYN-001",
            name="Synthetic value generator",
            method_type="synthetic",
            description="Not a biological assay. Used only for software tests.",
        ), actor_id="medusa-demo-seed")
        create_variable(db, VariableCreate(
            variable_code="SYNTHETIC_FEATURE_01",
            domain_id="DOM-002",
            display_name="Synthetic feature 01",
            canonical_unit="arbitrary_unit",
            allowed_units=["arbitrary_unit"],
            context_of_use="Software contract testing only",
            is_demo_only=True,
        ), actor_id="medusa-demo-seed")
    print("Synthetic demo records created.")


if __name__ == "__main__":
    main()
