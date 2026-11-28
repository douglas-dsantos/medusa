"""Snapshot-to-mapping workflow orchestration.

Revision ID: 0014_snapshot_mapping_workflow_orchestration
Revises: 0013_external_snapshot_staging_bridge
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0014_snapshot_mapping_workflow_orchestration"
down_revision = "0013_external_snapshot_staging_bridge"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    table = "biological_external_staging_workflows"
    if table not in set(inspect(bind).get_table_names()):
        op.create_table(
            table,
            sa.Column("workflow_id", sa.String(120), primary_key=True),
            sa.Column("bridge_id", sa.String(120), sa.ForeignKey("biological_external_staging_bridges.bridge_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("fetch_id", sa.String(120), sa.ForeignKey("biological_external_reference_fetches.fetch_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("source_catalog", sa.String(30), nullable=False),
            sa.Column("source_release", sa.String(120), nullable=False),
            sa.Column("source_response_digest", sa.String(64), nullable=False),
            sa.Column("staged_payload_digest", sa.String(64), nullable=False),
            sa.Column("workflow_version", sa.String(30), nullable=False),
            sa.Column("report_digest", sa.String(64), nullable=False),
            sa.Column("record_count", sa.Integer(), nullable=False),
            sa.Column("mapping_ids", sa.JSON(), nullable=False),
            sa.Column("workflow_report", sa.JSON(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("record_count >= 1 AND record_count <= 500", name="ck_external_workflow_record_count"),
        )
        op.create_index("ix_external_workflow_bridge_created", table, ["bridge_id", "created_at"])
        op.create_index("ix_external_workflow_import", table, ["import_id", "created_at"])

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


def downgrade():
    bind = op.get_bind()
    table = "biological_external_staging_workflows"
    if bind.dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    existing = set(inspect(bind).get_table_names())
    if table in existing:
        op.drop_index("ix_external_workflow_import", table_name=table)
        op.drop_index("ix_external_workflow_bridge_created", table_name=table)
        op.drop_table(table)
