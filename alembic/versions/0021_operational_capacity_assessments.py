"""Operational capacity assessments and retention simulations.

Revision ID: 0021_operational_capacity_assessments
Revises: 0020_operational_slos_alerts_backup_policies
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0021_operational_capacity_assessments"
down_revision = "0020_operational_slos_alerts_backup_policies"
branch_labels = None
depends_on = None


def _immutable_triggers(table: str):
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
        op.execute(
            f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
        )


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "biological_capacity_assessments" not in tables:
        op.create_table(
            "biological_capacity_assessments",
            sa.Column("assessment_id", sa.String(120), primary_key=True),
            sa.Column("status", sa.String(30), nullable=False),
            sa.Column("report_digest", sa.String(64), nullable=False),
            sa.Column("report_json", sa.JSON(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("status IN ('pass','warning','insufficient_data')", name="ck_bio_capacity_assessment_status"),
        )
        op.create_index("ix_bio_capacity_assessment_created", "biological_capacity_assessments", ["created_at"])
    _immutable_triggers("biological_capacity_assessments")
    if "biological_retention_simulations" not in tables:
        op.create_table(
            "biological_retention_simulations",
            sa.Column("simulation_id", sa.String(120), primary_key=True),
            sa.Column("table_name", sa.String(120), nullable=False),
            sa.Column("cutoff_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("candidate_count", sa.Integer(), nullable=False),
            sa.Column("report_digest", sa.String(64), nullable=False),
            sa.Column("report_json", sa.JSON(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("table_name = 'biological_alert_outbox'", name="ck_bio_retention_allowed_table"),
            sa.CheckConstraint("candidate_count >= 0", name="ck_bio_retention_candidate_count"),
        )
        op.create_index("ix_bio_retention_simulation_created", "biological_retention_simulations", ["created_at"])
    _immutable_triggers("biological_retention_simulations")


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_biological_retention_simulations_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_biological_retention_simulations_no_delete")
        op.execute("DROP TRIGGER IF EXISTS trg_biological_capacity_assessments_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_biological_capacity_assessments_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_biological_retention_simulations_no_update_delete ON biological_retention_simulations")
        op.execute("DROP TRIGGER IF EXISTS trg_biological_capacity_assessments_no_update_delete ON biological_capacity_assessments")
    if "biological_retention_simulations" in tables:
        indexes = {x["name"] for x in inspect(bind).get_indexes("biological_retention_simulations")}
        if "ix_bio_retention_simulation_created" in indexes:
            op.drop_index("ix_bio_retention_simulation_created", table_name="biological_retention_simulations")
        op.drop_table("biological_retention_simulations")
    if "biological_capacity_assessments" in tables:
        indexes = {x["name"] for x in inspect(bind).get_indexes("biological_capacity_assessments")}
        if "ix_bio_capacity_assessment_created" in indexes:
            op.drop_index("ix_bio_capacity_assessment_created", table_name="biological_capacity_assessments")
        op.drop_table("biological_capacity_assessments")
