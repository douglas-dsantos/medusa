"""Curator review workspace and immutable batch quality reports.

Revision ID: 0015_curator_review_workspace
Revises: 0014_snapshot_mapping_workflow_orchestration
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0015_curator_review_workspace"
down_revision = "0014_snapshot_mapping_workflow_orchestration"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    review_table = "biological_network_import_mapping_reviews"
    if review_table in set(inspector.get_table_names()):
        existing_columns = {column["name"] for column in inspector.get_columns(review_table)}
        for name, column_type in (
            ("source_record_digest", sa.String(64)),
            ("comparison_digest", sa.String(64)),
            ("reviewed_source_record", sa.JSON()),
            ("reviewed_canonical_snapshot", sa.JSON()),
        ):
            if name not in existing_columns:
                op.add_column(review_table, sa.Column(name, column_type, nullable=True))

    report_table = "biological_network_import_quality_reports"
    if report_table not in set(inspect(bind).get_table_names()):
        op.create_table(
            report_table,
            sa.Column("report_id", sa.String(120), primary_key=True),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("source_payload_digest", sa.String(64), nullable=False),
            sa.Column("report_digest", sa.String(64), nullable=False),
            sa.Column("mapping_count", sa.Integer(), nullable=False),
            sa.Column("quality_report", sa.JSON(), nullable=False),
            sa.Column("generated_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("mapping_count >= 0 AND mapping_count <= 10000", name="ck_bioimport_quality_mapping_count"),
        )
        op.create_index("ix_bioimport_quality_batch_created", report_table, ["import_id", "created_at"])

    if bind.dialect.name == "sqlite":
        op.execute(
            f"CREATE TRIGGER IF NOT EXISTS trg_{report_table}_no_update "
            f"BEFORE UPDATE ON {report_table} BEGIN SELECT RAISE(ABORT, '{report_table} is append-only'); END"
        )
        op.execute(
            f"CREATE TRIGGER IF NOT EXISTS trg_{report_table}_no_delete "
            f"BEFORE DELETE ON {report_table} BEGIN SELECT RAISE(ABORT, '{report_table} is append-only'); END"
        )
    elif bind.dialect.name == "postgresql":
        op.execute(
            f"CREATE TRIGGER trg_{report_table}_no_update_delete BEFORE UPDATE OR DELETE ON {report_table} "
            "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
        )


def downgrade():
    bind = op.get_bind()
    report_table = "biological_network_import_quality_reports"
    if bind.dialect.name == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{report_table}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{report_table}_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS trg_{report_table}_no_update_delete ON {report_table}")
    existing_tables = set(inspect(bind).get_table_names())
    if report_table in existing_tables:
        op.drop_index("ix_bioimport_quality_batch_created", table_name=report_table)
        op.drop_table(report_table)

    review_table = "biological_network_import_mapping_reviews"
    if review_table in set(inspect(bind).get_table_names()):
        existing_columns = {column["name"] for column in inspect(bind).get_columns(review_table)}
        for name in ("reviewed_canonical_snapshot", "reviewed_source_record", "comparison_digest", "source_record_digest"):
            if name in existing_columns:
                op.drop_column(review_table, name)
