"""Promotion readiness dry-run evaluations.

Revision ID: 0016_promotion_readiness_gate
Revises: 0015_curator_review_workspace
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0016_promotion_readiness_gate"
down_revision = "0015_curator_review_workspace"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    table = "biological_network_promotion_readiness_evaluations"
    if table not in set(inspect(bind).get_table_names()):
        op.create_table(
            table,
            sa.Column("evaluation_id", sa.String(120), primary_key=True),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("source_payload_digest", sa.String(64), nullable=False),
            sa.Column("evaluation_digest", sa.String(64), nullable=False),
            sa.Column("readiness_status", sa.String(20), nullable=False),
            sa.Column("mapping_count", sa.Integer(), nullable=False),
            sa.Column("mapping_ids", sa.JSON(), nullable=False),
            sa.Column("evaluation_report", sa.JSON(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("readiness_status IN ('ready','blocked')", name="ck_biopromotion_readiness_status"),
            sa.CheckConstraint("mapping_count >= 1 AND mapping_count <= 500", name="ck_biopromotion_readiness_count"),
        )
        op.create_index("ix_biopromotion_readiness_import_created", table, ["import_id", "created_at"])

    if bind.dialect.name == "sqlite":
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
    elif bind.dialect.name == "postgresql":
        op.execute(f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()")


def downgrade():
    bind = op.get_bind()
    table = "biological_network_promotion_readiness_evaluations"
    if bind.dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    if table in set(inspect(bind).get_table_names()):
        op.drop_index("ix_biopromotion_readiness_import_created", table_name=table)
        op.drop_table(table)
