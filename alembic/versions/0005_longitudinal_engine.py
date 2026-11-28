"""Allow longitudinal reports in the append-only intelligence registry.

Revision ID: 0005_longitudinal_engine
Revises: 0004_biological_intelligence
"""
from alembic import op

revision = "0005_longitudinal_engine"
down_revision = "0004_biological_intelligence"
branch_labels = None
depends_on = None

ENGINE_CHECK = "engine_name IN ('age', 'molecular', 'cell', 'tissue', 'organ', 'network', 'causal', 'longitudinal')"


def _drop_report_triggers(bind):
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_intelligence_reports_no_update_delete ON intelligence_reports")
    elif bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_intelligence_reports_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_intelligence_reports_no_delete")


def _create_report_triggers(bind):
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


def upgrade():
    bind = op.get_bind()
    _drop_report_triggers(bind)

    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("intelligence_reports", recreate="always") as batch_op:
            batch_op.drop_constraint("ck_intelligence_engine_name", type_="check")
            batch_op.create_check_constraint("ck_intelligence_engine_name", ENGINE_CHECK)
    else:
        op.drop_constraint("ck_intelligence_engine_name", "intelligence_reports", type_="check")
        op.create_check_constraint("ck_intelligence_engine_name", "intelligence_reports", ENGINE_CHECK)

    _create_report_triggers(bind)


def downgrade():
    # Existing longitudinal reports are retained. The legacy engine constraint is
    # not restored because doing so would make a non-destructive downgrade fail
    # for databases that already contain longitudinal reports.
    # This migration is intentionally forward-compatible and data-preserving.
    pass
