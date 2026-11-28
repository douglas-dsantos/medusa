"""Operational observability and immutable check reports.

Revision ID: 0019_operational_observability_checks
Revises: 0018_transactional_promotion_resilience
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0019_operational_observability_checks"
down_revision = "0018_transactional_promotion_resilience"
branch_labels = None
depends_on = None

TABLE = "biological_operational_checks"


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
    if TABLE not in set(inspect(bind).get_table_names()):
        op.create_table(
            TABLE,
            sa.Column("check_id", sa.String(120), primary_key=True),
            sa.Column("check_type", sa.String(40), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("report_digest", sa.String(64), nullable=False),
            sa.Column("report_json", sa.JSON(), nullable=False),
            sa.Column("executed_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "check_type IN ('ledger_integrity','database_readiness','backup_verification','restore_drill')",
                name="ck_bio_operational_check_type",
            ),
            sa.CheckConstraint("status IN ('pass','warning','fail')", name="ck_bio_operational_check_status"),
        )
        op.create_index("ix_bio_operational_check_type_created", TABLE, ["check_type", "created_at"])
    _immutable_triggers(TABLE)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{TABLE}_no_update_delete ON {TABLE}")
    if TABLE in set(inspect(bind).get_table_names()):
        op.drop_index("ix_bio_operational_check_type_created", table_name=TABLE)
        op.drop_table(TABLE)
