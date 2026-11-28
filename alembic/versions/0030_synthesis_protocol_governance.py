"""Versioned synthesis protocols, analysis plans, screening and selection snapshots."""
from alembic import op
from medusa.database import Base
from medusa.domain import models  # noqa: F401

revision = "0030_synthesis_protocol_governance"
down_revision = "0029_result_level_evidence_synthesis"
branch_labels = None
depends_on = None

TABLES = (
    "biological_evidence_synthesis_protocol_versions",
    "biological_evidence_synthesis_protocol_amendments",
    "biological_evidence_synthesis_analysis_plans",
    "biological_evidence_synthesis_protocol_selections",
    "biological_evidence_synthesis_protocol_selection_snapshots",
)

def _install_immutable_triggers(table: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        op.execute(f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()")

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
