"""Add append-only Biological Intelligence reports.

Revision ID: 0004_biological_intelligence
Revises: 0003_validation_lab
"""
from alembic import op
from sqlalchemy import inspect

from medusa.database import Base
from medusa.domain import models  # noqa: F401 - register ORM metadata

revision = "0004_biological_intelligence"
down_revision = "0003_validation_lab"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    table_name = "intelligence_reports"
    if table_name not in existing:
        Base.metadata.tables[table_name].create(bind=bind, checkfirst=True)

    if bind.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION medusa_prevent_intelligence_report_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
            END;
            $$ LANGUAGE plpgsql;
        """)
        op.execute("""
            CREATE TRIGGER trg_intelligence_reports_no_update_delete
            BEFORE UPDATE OR DELETE ON intelligence_reports
            FOR EACH ROW EXECUTE FUNCTION medusa_prevent_intelligence_report_mutation();
        """)
    elif bind.dialect.name == "sqlite":
        op.execute("""
            CREATE TRIGGER IF NOT EXISTS trg_intelligence_reports_no_update
            BEFORE UPDATE ON intelligence_reports
            BEGIN SELECT RAISE(ABORT, 'intelligence_reports is append-only'); END;
        """)
        op.execute("""
            CREATE TRIGGER IF NOT EXISTS trg_intelligence_reports_no_delete
            BEFORE DELETE ON intelligence_reports
            BEGIN SELECT RAISE(ABORT, 'intelligence_reports is append-only'); END;
        """)


def downgrade():
    # Deliberately preserve scientific reports; rollback is non-destructive.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_intelligence_reports_no_update_delete ON intelligence_reports")
    elif bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_intelligence_reports_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_intelligence_reports_no_delete")
