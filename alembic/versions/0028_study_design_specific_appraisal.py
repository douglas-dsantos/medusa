"""Study-design-specific appraisal, reviewer comparison and sensitivity scenarios.

Revision ID: 0028_study_design_specific_appraisal
Revises: 0027_evidence_harmonization_quality_signals
"""
from alembic import op
from medusa.database import Base
from medusa.domain import models  # noqa: F401 - register current metadata

revision = "0028_study_design_specific_appraisal"
down_revision = "0027_evidence_harmonization_quality_signals"
branch_labels = None
depends_on = None

TABLES = (
    "biological_study_appraisals",
    "biological_study_appraisal_comparisons",
    "biological_study_appraisal_sensitivities",
)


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
    for table in TABLES:
        Base.metadata.tables[table].create(bind=bind, checkfirst=True)
        _install_immutable_triggers(table)


def downgrade() -> None:
    bind = op.get_bind()
    for table in reversed(TABLES):
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        Base.metadata.tables[table].drop(bind=bind, checkfirst=True)
