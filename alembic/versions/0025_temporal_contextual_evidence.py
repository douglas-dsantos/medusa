"""Temporal and contextual evidence stratification.

Revision ID: 0025_temporal_contextual_evidence
Revises: 0024_mechanism_centered_evidence_maps
"""
from alembic import op
from medusa.database import Base
from medusa.domain import models  # noqa: F401 - register current metadata

revision = "0025_temporal_contextual_evidence"
down_revision = "0024_mechanism_centered_evidence_maps"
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
    # Initial revision uses Base.metadata.create_all(); checkfirst keeps this revision
    # compatible with both fresh databases and upgrades from a V4.11 database.
    Base.metadata.tables["biological_evidence_contexts"].create(bind=bind, checkfirst=True)
    Base.metadata.tables["biological_context_stratification_assessments"].create(bind=bind, checkfirst=True)
    _install_immutable_triggers("biological_evidence_contexts")
    _install_immutable_triggers("biological_context_stratification_assessments")


def downgrade() -> None:
    bind = op.get_bind()
    for table in ("biological_evidence_contexts", "biological_context_stratification_assessments"):
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        Base.metadata.tables[table].drop(bind=bind, checkfirst=True)
