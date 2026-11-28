"""Immutable synthesis eligibility adjudication reviews."""
from alembic import op
from medusa.database import Base
from medusa.domain import models  # noqa: F401

revision = "0033_synthesis_eligibility_adjudication"
down_revision = "0032_reproducible_synthesis_execution"
branch_labels = None
depends_on = None
TABLE = "biological_evidence_synthesis_eligibility_reviews"

def upgrade():
    bind = op.get_bind()
    Base.metadata.tables[TABLE].create(bind=bind, checkfirst=True)
    if bind.dialect.name == "sqlite":
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{TABLE}_no_update BEFORE UPDATE ON {TABLE} BEGIN SELECT RAISE(ABORT, '{TABLE} is append-only'); END")
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{TABLE}_no_delete BEFORE DELETE ON {TABLE} BEGIN SELECT RAISE(ABORT, '{TABLE} is append-only'); END")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_update_delete ON {TABLE}")
        op.execute(f"CREATE TRIGGER trg_{TABLE}_no_update_delete BEFORE UPDATE OR DELETE ON {TABLE} FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()")

def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_update_delete ON {TABLE}")
    Base.metadata.tables[TABLE].drop(bind=bind, checkfirst=True)
