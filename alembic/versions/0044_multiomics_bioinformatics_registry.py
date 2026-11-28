"""Append-only multi-omics bioinformatics analysis registry and typed context links.

Revision ID: 0044_multiomics_bioinformatics_registry
Revises: 0043_transcriptomics_attenuation_audits
"""
from alembic import op
from medusa.database import Base
from medusa.domain import models  # noqa: F401

revision = "0044_multiomics_bioinformatics_registry"
down_revision = "0043_transcriptomics_attenuation_audits"
branch_labels = None
depends_on = None

TABLES = (
    ("multiomics_analyses", "trg_multiomics_analyses_no_update_delete"),
    ("multiomics_analysis_links", "trg_multiomics_links_no_update_delete"),
)


def upgrade():
    bind = op.get_bind()
    for table, pg_trigger in TABLES:
        Base.metadata.tables[table].create(bind=bind, checkfirst=True)
        if bind.dialect.name == "sqlite":
            op.execute(
                f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
            )
            op.execute(
                f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END"
            )
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS {pg_trigger} ON {table}")
            op.execute(
                f"CREATE TRIGGER {pg_trigger} BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
            )


def downgrade():
    bind = op.get_bind()
    for table, pg_trigger in reversed(TABLES):
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS {pg_trigger} ON {table}")
        Base.metadata.tables[table].drop(bind=bind, checkfirst=True)

