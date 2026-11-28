"""Append-only cross-contrast transcriptomics interpretive audit registry.

Revision ID: 0043_transcriptomics_attenuation_audits
Revises: 0042_transcriptomics_analysis_registry
"""
from alembic import op
from medusa.database import Base
from medusa.domain import models  # noqa: F401

revision = "0043_transcriptomics_attenuation_audits"
down_revision = "0042_transcriptomics_analysis_registry"
branch_labels = None
depends_on = None

TABLE = "transcriptomics_interpretive_audits"
PG_TRIGGER = "trg_tx_interpretive_audits_no_update_delete"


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
        op.execute(f"DROP TRIGGER IF EXISTS {PG_TRIGGER} ON {TABLE}")
        op.execute(
            f"CREATE TRIGGER {PG_TRIGGER} BEFORE UPDATE OR DELETE ON {TABLE} "
            "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
        )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS {PG_TRIGGER} ON {TABLE}")
    Base.metadata.tables[TABLE].drop(bind=bind, checkfirst=True)

