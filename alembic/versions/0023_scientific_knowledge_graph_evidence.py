"""Scientific knowledge graph evidence contracts and governance assessment.

Revision ID: 0023_scientific_knowledge_graph_evidence
Revises: 0022_scientific_platform_governance
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0023_scientific_knowledge_graph_evidence"
down_revision = "0022_scientific_platform_governance"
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
        # Trigger replacement is intentionally idempotent for environments that
        # were partially migrated by an earlier deployment attempt.
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        op.execute(
            f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
        )


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    evidence_table = "biological_network_evidence"
    tables = set(inspector.get_table_names())
    if evidence_table not in tables:
        raise RuntimeError("biological_network_evidence table is required")

    desired_columns = {
        "study_design": sa.Column("study_design", sa.String(40), nullable=False, server_default="unknown"),
        "claim_scope": sa.Column("claim_scope", sa.String(40), nullable=False, server_default="unknown"),
        "causal_inference_basis": sa.Column("causal_inference_basis", sa.Text(), nullable=True),
        "domain_codes": sa.Column("domain_codes", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        "mechanism_codes": sa.Column("mechanism_codes", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    }
    checks = {
        "ck_bionevidence_study_design": "study_design IN ('interventional_experimental','observational','in_vitro','in_silico','systematic_review','database_curated','case_report','unknown')",
        "ck_bionevidence_claim_scope": "claim_scope IN ('direct_observation','statistical_association','mechanistic_hypothesis','causal_evidence','unknown')",
        "ck_bionevidence_causal_scope": "claim_scope <> 'causal_evidence' OR (evidence_class <> 'hypothesis' AND study_design IN ('interventional_experimental','in_vitro','systematic_review') AND causal_inference_basis IS NOT NULL AND length(causal_inference_basis) >= 20)",
        "ck_bionevidence_causal_basis_scope": "causal_inference_basis IS NULL OR claim_scope IN ('causal_evidence','mechanistic_hypothesis')",
    }
    existing_columns = {item["name"] for item in inspector.get_columns(evidence_table)}
    existing_checks = {item["name"] for item in inspector.get_check_constraints(evidence_table)}
    missing_columns = [name for name in desired_columns if name not in existing_columns]
    missing_checks = [name for name in checks if name not in existing_checks]

    if bind.dialect.name == "sqlite" and (missing_columns or missing_checks):
        # SQLite cannot ADD CHECK constraints in-place. Rebuild the table while
        # preserving existing rows, indexes, FKs and immutable behavior.
        op.execute("DROP TRIGGER IF EXISTS trg_biological_network_evidence_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_biological_network_evidence_no_delete")
        with op.batch_alter_table(evidence_table, recreate="always") as batch:
            for name in missing_columns:
                batch.add_column(desired_columns[name])
            for name in missing_checks:
                batch.create_check_constraint(name, checks[name])
        _immutable_triggers(evidence_table)
    else:
        if missing_columns:
            with op.batch_alter_table(evidence_table) as batch:
                for name in missing_columns:
                    batch.add_column(desired_columns[name])
        if bind.dialect.name == "postgresql":
            for name in missing_checks:
                op.create_check_constraint(name, evidence_table, checks[name])

    if "biological_knowledge_graph_assessments" not in tables:
        op.create_table(
            "biological_knowledge_graph_assessments",
            sa.Column("assessment_id", sa.String(120), primary_key=True),
            sa.Column("status", sa.String(30), nullable=False),
            sa.Column("report_digest", sa.String(64), nullable=False),
            sa.Column("report_json", sa.JSON(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("status IN ('pass','warning','fail','insufficient_data')", name="ck_bio_kg_assessment_status"),
        )
        op.create_index("ix_bio_kg_assessment_created", "biological_knowledge_graph_assessments", ["created_at"])
    _immutable_triggers("biological_knowledge_graph_assessments")


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    assessment_table = "biological_knowledge_graph_assessments"
    if assessment_table in tables:
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{assessment_table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{assessment_table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{assessment_table}_no_update_delete ON {assessment_table}")
        indexes = {item["name"] for item in inspect(bind).get_indexes(assessment_table)}
        if "ix_bio_kg_assessment_created" in indexes:
            op.drop_index("ix_bio_kg_assessment_created", table_name=assessment_table)
        op.drop_table(assessment_table)

    evidence_table = "biological_network_evidence"
    if evidence_table in tables:
        columns = {item["name"] for item in inspect(bind).get_columns(evidence_table)}
        if bind.dialect.name == "sqlite":
            op.execute("DROP TRIGGER IF EXISTS trg_biological_network_evidence_no_update")
            op.execute("DROP TRIGGER IF EXISTS trg_biological_network_evidence_no_delete")
            existing_checks = {item["name"] for item in inspect(bind).get_check_constraints(evidence_table)}
            with op.batch_alter_table(evidence_table, recreate="always") as batch:
                for name in ("ck_bionevidence_causal_basis_scope", "ck_bionevidence_causal_scope", "ck_bionevidence_claim_scope", "ck_bionevidence_study_design"):
                    if name in existing_checks:
                        batch.drop_constraint(name, type_="check")
                for name in ("mechanism_codes", "domain_codes", "causal_inference_basis", "claim_scope", "study_design"):
                    if name in columns:
                        batch.drop_column(name)
            _immutable_triggers(evidence_table)
        else:
            if bind.dialect.name == "postgresql":
                for name in ("ck_bionevidence_causal_basis_scope", "ck_bionevidence_causal_scope", "ck_bionevidence_claim_scope", "ck_bionevidence_study_design"):
                    existing_checks = {item["name"] for item in inspect(bind).get_check_constraints(evidence_table)}
                    if name in existing_checks:
                        op.drop_constraint(name, evidence_table, type_="check")
            with op.batch_alter_table(evidence_table) as batch:
                for name in ("mechanism_codes", "domain_codes", "causal_inference_basis", "claim_scope", "study_design"):
                    if name in columns:
                        batch.drop_column(name)
            _immutable_triggers(evidence_table)
