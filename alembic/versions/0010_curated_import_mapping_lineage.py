"""Controlled canonical mapping, independent mapping review and provenance lineage.

Revision ID: 0010_curated_import_mapping_lineage
Revises: 0009_evidence_review_network_versioning
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0010_curated_import_mapping_lineage"
down_revision = "0009_evidence_review_network_versioning"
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
    if "biological_network_import_mappings" not in existing:
        op.create_table(
            "biological_network_import_mappings",
            sa.Column("mapping_id", sa.String(120), primary_key=True),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("record_index", sa.Integer(), nullable=False),
            sa.Column("source_identifier", sa.String(300), nullable=False),
            sa.Column("canonical_entity_type", sa.String(20), nullable=False),
            sa.Column("canonical_entity_id", sa.String(120)),
            sa.Column("mapping_status", sa.String(20), nullable=False),
            sa.Column("mapping_strategy", sa.String(30), nullable=False),
            sa.Column("proposed_payload", sa.JSON(), nullable=False),
            sa.Column("source_record_digest", sa.String(64), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("canonical_entity_type IN ('node','edge','evidence')", name="ck_bioimport_mapping_entity_type"),
            sa.CheckConstraint("mapping_status IN ('new','matched','ambiguous','unmapped','conflict')", name="ck_bioimport_mapping_status"),
            sa.CheckConstraint("mapping_strategy IN ('exact_identifier','cross_reference','label_candidate','manual')", name="ck_bioimport_mapping_strategy"),
            sa.CheckConstraint("record_index >= 0", name="ck_bioimport_mapping_record_index"),
        )
        op.create_index("ix_bioimport_mapping_batch_record", "biological_network_import_mappings", ["import_id", "record_index"])

    existing = _table_names(bind)
    if "biological_network_import_mapping_reviews" not in existing:
        op.create_table(
            "biological_network_import_mapping_reviews",
            sa.Column("review_id", sa.String(120), primary_key=True),
            sa.Column("mapping_id", sa.String(120), sa.ForeignKey("biological_network_import_mappings.mapping_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("decision", sa.String(20), nullable=False),
            sa.Column("rationale", sa.Text(), nullable=False),
            sa.Column("reviewed_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("decision IN ('approve','reject','request_changes')", name="ck_bioimport_mapping_review_decision"),
        )
        op.create_index("ix_bioimport_mapping_review_created", "biological_network_import_mapping_reviews", ["mapping_id", "created_at"])

    existing = _table_names(bind)
    if "biological_network_import_license_reviews" not in existing:
        op.create_table(
            "biological_network_import_license_reviews",
            sa.Column("review_id", sa.String(120), primary_key=True),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("decision", sa.String(30), nullable=False),
            sa.Column("license_name", sa.String(200), nullable=False),
            sa.Column("license_reference", sa.String(1000), nullable=False),
            sa.Column("terms_checked", sa.Boolean(), nullable=False),
            sa.Column("ingestion_permitted", sa.Boolean(), nullable=False),
            sa.Column("redistribution_allowed", sa.Boolean(), nullable=False),
            sa.Column("derivative_allowed", sa.Boolean(), nullable=False),
            sa.Column("attribution_required", sa.Boolean(), nullable=False),
            sa.Column("attribution_text", sa.Text(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False),
            sa.Column("reviewed_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("decision IN ('approved_for_ingestion','blocked','needs_clarification')", name="ck_bioimport_license_decision"),
        )
        op.create_index("ix_bioimport_license_batch_created", "biological_network_import_license_reviews", ["import_id", "created_at"])

    existing = _table_names(bind)
    if "biological_network_import_promotions" not in existing:
        op.create_table(
            "biological_network_import_promotions",
            sa.Column("promotion_id", sa.String(120), primary_key=True),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("mapping_ids", sa.JSON(), nullable=False),
            sa.Column("lineage_digest", sa.String(64), nullable=False),
            sa.Column("license_review_id", sa.String(120), sa.ForeignKey("biological_network_import_license_reviews.review_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("promoted_count", sa.Integer(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("promoted_count >= 1", name="ck_bioimport_promoted_count_positive"),
        )

    existing = _table_names(bind)
    if "biological_network_provenance_lineage" not in existing:
        op.create_table(
            "biological_network_provenance_lineage",
            sa.Column("lineage_id", sa.String(120), primary_key=True),
            sa.Column("promotion_id", sa.String(120), sa.ForeignKey("biological_network_import_promotions.promotion_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("license_review_id", sa.String(120), sa.ForeignKey("biological_network_import_license_reviews.review_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("mapping_id", sa.String(120), sa.ForeignKey("biological_network_import_mappings.mapping_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("canonical_entity_type", sa.String(20), nullable=False),
            sa.Column("canonical_entity_id", sa.String(120), nullable=False),
            sa.Column("source_catalog", sa.String(30), nullable=False),
            sa.Column("source_release", sa.String(120), nullable=False),
            sa.Column("source_record_digest", sa.String(64), nullable=False),
            sa.Column("source_identifier", sa.String(300), nullable=False),
            sa.Column("mapping_strategy", sa.String(30), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("canonical_entity_type IN ('node','edge','evidence')", name="ck_biolineage_entity_type"),
            sa.UniqueConstraint("mapping_id", name="uq_biolineage_mapping"),
        )
        op.create_index("ix_biolineage_entity", "biological_network_provenance_lineage", ["canonical_entity_type", "canonical_entity_id"])
        op.create_index("ix_biolineage_import", "biological_network_provenance_lineage", ["import_id", "created_at"])

    _immutable_triggers(bind, (
        "biological_network_import_mappings",
        "biological_network_import_mapping_reviews",
        "biological_network_import_license_reviews",
        "biological_network_import_promotions",
        "biological_network_provenance_lineage",
    ))


def downgrade():
    bind = op.get_bind()
    tables = (
        "biological_network_provenance_lineage",
        "biological_network_import_promotions",
        "biological_network_import_license_reviews",
        "biological_network_import_mapping_reviews",
        "biological_network_import_mappings",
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
