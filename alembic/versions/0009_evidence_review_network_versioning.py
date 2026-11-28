"""Add immutable evidence review, network versioning, and staged import records.

Revision ID: 0009_evidence_review_network_versioning
Revises: 0008_biological_networks
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0009_evidence_review_network_versioning"
down_revision = "0008_biological_networks"
branch_labels = None
depends_on = None


def _table_names(bind):
    return set(inspect(bind).get_table_names())


def _immutable_triggers(bind, tables):
    for table in tables:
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
    existing = _table_names(bind)

    if "biological_networks" not in existing:
        op.create_table(
            "biological_networks",
            sa.Column("network_id", sa.String(120), primary_key=True),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    existing = _table_names(bind)
    if "biological_network_versions" not in existing:
        op.create_table(
            "biological_network_versions",
            sa.Column("network_version_id", sa.String(160), primary_key=True),
            sa.Column("network_id", sa.String(120), sa.ForeignKey("biological_networks.network_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("version_number", sa.Integer(), nullable=False),
            sa.Column("snapshot_json", sa.JSON(), nullable=False),
            sa.Column("snapshot_digest", sa.String(64), nullable=False),
            sa.Column("change_summary", sa.String(2000), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("version_number >= 1", name="ck_bionetwork_version_positive"),
            sa.UniqueConstraint("network_id", "version_number", name="uq_bionetwork_version_number"),
        )
        op.create_index("ix_bionetwork_versions_created", "biological_network_versions", ["network_id", "created_at"])

    existing = _table_names(bind)
    if "biological_network_evidence" not in existing:
        op.create_table(
            "biological_network_evidence",
            sa.Column("evidence_id", sa.String(120), primary_key=True),
            sa.Column("edge_id", sa.String(120), sa.ForeignKey("biological_network_edges.edge_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("source_type", sa.String(30), nullable=False),
            sa.Column("source_reference", sa.String(1000), nullable=False),
            sa.Column("evidence_class", sa.String(30), nullable=False),
            sa.Column("evidence_direction", sa.String(20), nullable=False),
            sa.Column("evidence_level", sa.String(2), nullable=False),
            sa.Column("study_context", sa.JSON(), nullable=False),
            sa.Column("limitations", sa.JSON(), nullable=False),
            sa.Column("source_release", sa.String(120)),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("source_type IN ('doi','pmid','url','database_id','internal_reference')", name="ck_bionevidence_source_type"),
            sa.CheckConstraint("evidence_class IN ('experimental','curated_database','computational','literature','hypothesis')", name="ck_bionevidence_class"),
            sa.CheckConstraint("evidence_direction IN ('supports','contradicts','unclear')", name="ck_bionevidence_direction"),
            sa.CheckConstraint("evidence_level IN ('E0','E1','E2','E3','E4','E5','E6')", name="ck_bionevidence_level"),
        )
        op.create_index("ix_bionevidence_edge_created", "biological_network_evidence", ["edge_id", "created_at"])

    existing = _table_names(bind)
    if "biological_network_evidence_reviews" not in existing:
        op.create_table(
            "biological_network_evidence_reviews",
            sa.Column("review_id", sa.String(120), primary_key=True),
            sa.Column("evidence_id", sa.String(120), sa.ForeignKey("biological_network_evidence.evidence_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("review_decision", sa.String(20), nullable=False),
            sa.Column("quality_assessment", sa.String(20), nullable=False),
            sa.Column("review_status", sa.String(20), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False),
            sa.Column("limitations", sa.JSON(), nullable=False),
            sa.Column("reviewer_id", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("review_decision IN ('supports','contradicts','uncertain')", name="ck_bioreview_decision"),
            sa.CheckConstraint("quality_assessment IN ('high','moderate','low','very_low','not_assessed')", name="ck_bioreview_quality"),
            sa.CheckConstraint("review_status IN ('accepted','needs_revision','rejected')", name="ck_bioreview_status"),
        )
        op.create_index("ix_bioreview_evidence_created", "biological_network_evidence_reviews", ["evidence_id", "created_at"])

    existing = _table_names(bind)
    if "biological_network_import_batches" not in existing:
        op.create_table(
            "biological_network_import_batches",
            sa.Column("import_id", sa.String(120), primary_key=True),
            sa.Column("source_catalog", sa.String(30), nullable=False),
            sa.Column("source_release", sa.String(120), nullable=False),
            sa.Column("source_uri", sa.String(1000)),
            sa.Column("data_format", sa.String(10), nullable=False),
            sa.Column("payload_digest", sa.String(64), nullable=False),
            sa.Column("mapping_profile", sa.JSON(), nullable=False),
            sa.Column("record_count", sa.Integer(), nullable=False),
            sa.Column("staged_records", sa.JSON(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("source_catalog IN ('reactome','string_db','biogrid','kegg','gene_ontology','generic')", name="ck_bioimport_catalog"),
            sa.CheckConstraint("data_format IN ('json','csv','tsv')", name="ck_bioimport_format"),
            sa.CheckConstraint("record_count >= 1 AND record_count <= 500", name="ck_bioimport_record_count"),
        )
        op.create_index("ix_bioimport_catalog_created", "biological_network_import_batches", ["source_catalog", "created_at"])

    _immutable_triggers(bind, (
        "biological_networks", "biological_network_versions",
        "biological_network_evidence", "biological_network_evidence_reviews",
        "biological_network_import_batches",
    ))


def downgrade():
    bind = op.get_bind()
    tables = (
        "biological_network_import_batches", "biological_network_evidence_reviews",
        "biological_network_evidence", "biological_network_versions", "biological_networks",
    )
    for table in tables:
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    for table in tables:
        if table in _table_names(bind):
            op.drop_table(table)
