"""Add immutable validation protocols and evaluation reports.

Revision ID: 0003_validation_lab
Revises: 0002_research_reproducibility_security
"""
from alembic import op
from sqlalchemy import inspect

from medusa.database import Base
from medusa.domain import models  # noqa: F401 - register ORM metadata

revision = "0003_validation_lab"
down_revision = "0002_research_reproducibility_security"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for table_name in ("validation_protocols", "validation_runs", "validation_run_events"):
        if table_name not in existing:
            Base.metadata.tables[table_name].create(bind=bind, checkfirst=True)

    immutable_tables = ("validation_protocols", "validation_runs", "validation_run_events")
    if bind.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION medusa_prevent_validation_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
            END;
            $$ LANGUAGE plpgsql;
        """)
        for table in immutable_tables:
            op.execute(f"""
                CREATE TRIGGER trg_{table}_no_update_delete
                BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION medusa_prevent_validation_mutation();
            """)
    elif bind.dialect.name == "sqlite":
        for table in immutable_tables:
            op.execute(f"""
                CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update
                BEFORE UPDATE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;
            """)
            op.execute(f"""
                CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete
                BEFORE DELETE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;
            """)


def downgrade():
    # Intentionally non-destructive: preserve validation history and reports.
    bind = op.get_bind()
    tables = ("validation_protocols", "validation_runs", "validation_run_events")
    if bind.dialect.name == "postgresql":
        for table in tables:
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    elif bind.dialect.name == "sqlite":
        for table in tables:
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
