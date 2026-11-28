"""Mechanism-centered evidence maps, cross-domain context and hypothesis candidates.

Revision ID: 0024_mechanism_centered_evidence_maps
Revises: 0023_scientific_knowledge_graph_evidence
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0024_mechanism_centered_evidence_maps"
down_revision = "0023_scientific_knowledge_graph_evidence"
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
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        op.execute(
            f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
        )


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    if "biological_mechanism_map_snapshots" not in tables:
        op.create_table(
        "biological_mechanism_map_snapshots",
        sa.Column("snapshot_id", sa.String(120), primary_key=True),
        sa.Column("scope_type", sa.String(30), nullable=False),
        sa.Column("filters_json", sa.JSON(), nullable=False),
        sa.Column("snapshot_json", sa.JSON(), nullable=False),
        sa.Column("snapshot_digest", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("scope_type IN ('mechanism','cross_domain','combined')", name="ck_biomech_map_scope"),
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("biological_mechanism_map_snapshots")}
    if "ix_biomech_map_created" not in indexes:
        op.create_index("ix_biomech_map_created", "biological_mechanism_map_snapshots", ["created_at"])
    _immutable_triggers("biological_mechanism_map_snapshots")

    if "biological_mechanistic_hypothesis_candidates" not in tables:
        op.create_table(
        "biological_mechanistic_hypothesis_candidates",
        sa.Column("candidate_id", sa.String(120), primary_key=True),
        sa.Column("edge_id", sa.String(120), sa.ForeignKey("biological_network_edges.edge_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("mechanism_code", sa.String(20), sa.ForeignKey("mechanisms.mechanism_code", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_domain_code", sa.String(20), sa.ForeignKey("biological_domains.domain_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("target_domain_code", sa.String(20), sa.ForeignKey("biological_domains.domain_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("context_classification", sa.String(40), nullable=False),
        sa.Column("relation_type", sa.String(40), nullable=False),
        sa.Column("registered_causal_status", sa.String(30), nullable=False),
        sa.Column("candidate_status", sa.String(50), nullable=False),
        sa.Column("hypothesis_statement", sa.Text(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("review_context_json", sa.JSON(), nullable=False),
        sa.Column("supporting_evidence_ids", sa.JSON(), nullable=False),
        sa.Column("contradictory_evidence_ids", sa.JSON(), nullable=False),
        sa.Column("missing_requirements", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("input_digest", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("candidate_status IN ('blocked_conflicting_evidence','requires_more_evidence','eligible_for_model_design_review')", name="ck_biomech_candidate_status"),
        sa.CheckConstraint("context_classification IN ('registered_cross_organ_edge','cross_domain_edge')", name="ck_biomech_candidate_context"),
        sa.CheckConstraint("source_domain_code <> target_domain_code", name="ck_biomech_candidate_distinct_domains"),
        sa.UniqueConstraint("candidate_id", "input_digest", name="uq_biomech_candidate_input"),
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("biological_mechanistic_hypothesis_candidates")}
    if "ix_biomech_candidate_edge" not in indexes:
        op.create_index("ix_biomech_candidate_edge", "biological_mechanistic_hypothesis_candidates", ["edge_id", "created_at"])
    _immutable_triggers("biological_mechanistic_hypothesis_candidates")


def downgrade():
    bind = op.get_bind()
    for table, index in (
        ("biological_mechanistic_hypothesis_candidates", "ix_biomech_candidate_edge"),
        ("biological_mechanism_map_snapshots", "ix_biomech_map_created"),
    ):
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        op.drop_index(index, table_name=table)
        op.drop_table(table)
