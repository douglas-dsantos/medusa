"""Context ontology mapping and cohort comparability.

Revision ID: 0026_context_ontology_cohort_comparability
Revises: 0025_temporal_contextual_evidence
"""
from alembic import op
from medusa.database import Base
from medusa.domain import models  # noqa: F401 - register current metadata

revision = "0026_context_ontology_cohort_comparability"
down_revision = "0025_temporal_contextual_evidence"
branch_labels = None
depends_on = None


def _install_immutable_triggers(table: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(
            f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update "
            f"BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
        )
        op.execute(
            f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete "
            f"BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
        )
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        op.execute(
            f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
        )


def upgrade() -> None:
    bind = op.get_bind()
    names = (
        "biological_context_ontology_mappings",
        "biological_context_ontology_mapping_reviews",
        "biological_cohort_flow_records",
        "biological_cohort_comparability_assessments",
    )
    # checkfirst matches the project's initial create_all migration convention.
    for name in names:
        Base.metadata.tables[name].create(bind=bind, checkfirst=True)
        _install_immutable_triggers(name)


def downgrade() -> None:
    bind = op.get_bind()
    names = (
        "biological_context_ontology_mappings",
        "biological_context_ontology_mapping_reviews",
        "biological_cohort_flow_records",
        "biological_cohort_comparability_assessments",
    )
    for name in reversed(names):
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{name}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{name}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{name}_no_update_delete ON {name}")
        Base.metadata.tables[name].drop(bind=bind, checkfirst=True)
