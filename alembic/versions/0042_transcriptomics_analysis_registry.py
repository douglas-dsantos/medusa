"""Append-only transcriptomics analysis registry and typed context links.

Revision ID: 0042_transcriptomics_analysis_registry
Revises: 0041_integrated_biological_model_links
"""
from alembic import op
from medusa.database import Base
from medusa.domain import models  # noqa: F401

revision = "0042_transcriptomics_analysis_registry"
down_revision = "0041_integrated_biological_model_links"
branch_labels = None
depends_on = None

TABLES = ("transcriptomics_analyses", "transcriptomics_analysis_links")


def upgrade():
    bind = op.get_bind()
    for table in TABLES:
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
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
            op.execute(
                f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
            )


def downgrade():
    bind = op.get_bind()
    for table in reversed(TABLES):
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        Base.metadata.tables[table].drop(bind=bind, checkfirst=True)
