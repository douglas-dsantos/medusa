"""External source snapshot to curated staging bridge.

Revision ID: 0013_external_snapshot_staging_bridge
Revises: 0012_external_reference_adapters
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0013_external_snapshot_staging_bridge"
down_revision = "0012_external_reference_adapters"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    table = "biological_external_staging_bridges"
    if table not in set(inspect(bind).get_table_names()):
        op.create_table(
            table,
            sa.Column("bridge_id", sa.String(120), primary_key=True),
            sa.Column("fetch_id", sa.String(120), sa.ForeignKey("biological_external_reference_fetches.fetch_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("source_catalog", sa.String(30), nullable=False),
            sa.Column("source_release", sa.String(120), nullable=False),
            sa.Column("source_response_digest", sa.String(64), nullable=False),
            sa.Column("staged_payload_digest", sa.String(64), nullable=False),
            sa.Column("transform_version", sa.String(30), nullable=False),
            sa.Column("record_count", sa.Integer(), nullable=False),
            sa.Column("transformation_report", sa.JSON(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("source_catalog IN ('hgnc','uniprot','reactome')", name="ck_external_bridge_catalog"),
            sa.CheckConstraint("record_count >= 1 AND record_count <= 500", name="ck_external_bridge_record_count"),
            sa.UniqueConstraint("fetch_id", name="uq_external_bridge_fetch"),
            sa.UniqueConstraint("import_id", name="uq_external_bridge_import"),
        )
        op.create_index("ix_external_bridge_created", table, ["created_at"])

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
    table = "biological_external_staging_bridges"
    if bind.dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    op.drop_index("ix_external_bridge_created", table_name=table)
    op.drop_table(table)
