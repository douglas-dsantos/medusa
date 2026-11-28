"""Biological network registry with evidence-aware immutable nodes and edges.

Revision ID: 0008_biological_networks
Revises: 0007_mechanistic_modeling
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0008_biological_networks"
down_revision = "0007_mechanistic_modeling"
branch_labels = None
depends_on = None


def _triggers(bind, tables):
    for table in tables:
        if bind.dialect.name == "sqlite":
            op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
            op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
        elif bind.dialect.name == "postgresql":
            op.execute(f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()")


def upgrade():
    bind = op.get_bind(); existing = set(inspect(bind).get_table_names())
    if "biological_network_nodes" not in existing:
        op.create_table("biological_network_nodes",
            sa.Column("node_id", sa.String(120), primary_key=True), sa.Column("label", sa.String(200), nullable=False),
            sa.Column("node_type", sa.String(30), nullable=False), sa.Column("organism_code", sa.String(40), nullable=False),
            sa.Column("taxon_id", sa.String(30)), sa.Column("identifiers", sa.JSON(), nullable=False),
            sa.Column("domain_codes", sa.JSON(), nullable=False), sa.Column("description", sa.Text(), nullable=False),
            sa.Column("synthetic", sa.Boolean(), nullable=False), sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("node_type IN ('gene','protein','metabolite','cell_type','process','organ','system','phenotype')", name="ck_bionode_type"))
    if "biological_network_edges" not in set(inspect(bind).get_table_names()):
        op.create_table("biological_network_edges",
            sa.Column("edge_id", sa.String(120), primary_key=True),
            sa.Column("source_node_id", sa.String(120), sa.ForeignKey("biological_network_nodes.node_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("target_node_id", sa.String(120), sa.ForeignKey("biological_network_nodes.node_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("relation_type", sa.String(40), nullable=False), sa.Column("directed", sa.Boolean(), nullable=False),
            sa.Column("effect_polarity", sa.String(20), nullable=False), sa.Column("evidence_class", sa.String(30), nullable=False),
            sa.Column("causal_status", sa.String(30), nullable=False), sa.Column("confidence", sa.Float()),
            sa.Column("source_type", sa.String(30), nullable=False), sa.Column("source_reference", sa.String(500), nullable=False),
            sa.Column("evidence_note", sa.Text(), nullable=False), sa.Column("context", sa.JSON(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("relation_type IN ('physical_interaction','catalysis','regulation','association','coexpression','transport','process_membership','organ_cross_talk')", name="ck_bioedge_relation"),
            sa.CheckConstraint("evidence_class IN ('experimental','curated_database','computational','literature','hypothesis')", name="ck_bioedge_evidence_class"),
            sa.CheckConstraint("causal_status IN ('observed_interaction','association_only','causal_hypothesis','causal_supported','unknown')", name="ck_bioedge_causal_status"),
            sa.CheckConstraint("effect_polarity IN ('positive','negative','unknown','not_applicable')", name="ck_bioedge_polarity"),
            sa.CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="ck_bioedge_confidence"))
    inspector = inspect(bind)
    if "ix_bionode_type_label" not in {i["name"] for i in inspector.get_indexes("biological_network_nodes")}: op.create_index("ix_bionode_type_label", "biological_network_nodes", ["node_type", "label"])
    if "ix_bioedge_source_target" not in {i["name"] for i in inspect(bind).get_indexes("biological_network_edges")}: op.create_index("ix_bioedge_source_target", "biological_network_edges", ["source_node_id", "target_node_id"])
    _triggers(bind, ("biological_network_nodes", "biological_network_edges"))


def downgrade():
    bind = op.get_bind()
    for table in ("biological_network_edges", "biological_network_nodes"):
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update"); op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql": op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    op.drop_index("ix_bioedge_source_target", table_name="biological_network_edges")
    op.drop_table("biological_network_edges")
    op.drop_index("ix_bionode_type_label", table_name="biological_network_nodes")
    op.drop_table("biological_network_nodes")
