"""Immutable profile-likelihood and identifiability benchmark records."""
from alembic import op
from medusa.database import Base
from medusa.domain import models  # noqa: F401

revision = "0039_profile_likelihood_diagnostics"
down_revision = "0038_variance_component_estimation"
branch_labels = None
depends_on = None
TABLE = "biological_evidence_synthesis_profile_likelihood_benchmarks"


def upgrade():
    bind = op.get_bind()
    Base.metadata.tables[TABLE].create(bind=bind, checkfirst=True)
    if bind.dialect.name == "sqlite":
        op.execute(
            f"CREATE TRIGGER IF NOT EXISTS trg_{TABLE}_no_update BEFORE UPDATE ON {TABLE} "
            f"BEGIN SELECT RAISE(ABORT, '{TABLE} is append-only'); END"
        )
        op.execute(
            f"CREATE TRIGGER IF NOT EXISTS trg_{TABLE}_no_delete BEFORE DELETE ON {TABLE} "
            f"BEGIN SELECT RAISE(ABORT, '{TABLE} is append-only'); END"
        )
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_update_delete ON {TABLE}")
        op.execute(
            f"CREATE TRIGGER trg_{TABLE}_no_update_delete BEFORE UPDATE OR DELETE ON {TABLE} "
            "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
        )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_update_delete ON {TABLE}")
    Base.metadata.tables[TABLE].drop(bind=bind, checkfirst=True)
