"""Add research registry, model-run provenance, variable ontology, and local auth.

Revision ID: 0002_research_reproducibility_security
Revises: 0001_initial_data_core
"""
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from medusa.database import Base
from medusa.domain import models  # noqa: F401
from medusa.domain.models import MechanismModel
from medusa.domain.research_catalog import MECHANISMS
from medusa.domain.research_services import HALLMARKS_REFERENCE, seed_core_sources

revision = "0002_research_reproducibility_security"
down_revision = "0001_initial_data_core"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Create new tables in dependency order, but remain safe when 0001 was applied
    # with a newer metadata snapshot and already created some of these tables.
    new_tables = [
        "user_accounts", "mechanisms", "research_studies", "evidence_sources",
        "evidence_claims", "model_runs", "model_run_inputs", "model_run_outputs",
        "model_run_events",
    ]
    for table_name in new_tables:
        if table_name not in existing_tables:
            Base.metadata.tables[table_name].create(bind=bind, checkfirst=True)

    # Backward-compatible column additions for installations created by V3.2.1.
    inspector = inspect(bind)
    columns = {t: {c["name"] for c in inspector.get_columns(t)} for t in inspector.get_table_names()}
    variable_columns = [
        ("ontology_system", "VARCHAR(120)"),
        ("ontology_code", "VARCHAR(120)"),
        ("biological_scale", "VARCHAR(30) NOT NULL DEFAULT 'organ'"),
        ("value_type", "VARCHAR(30) NOT NULL DEFAULT 'numeric'"),
        ("measurement_kind", "VARCHAR(30) NOT NULL DEFAULT 'direct'"),
        ("temporal_context", "VARCHAR(30) NOT NULL DEFAULT 'snapshot'"),
        ("unit_dimension", "VARCHAR(80)"),
    ]
    for col, ddl in variable_columns:
        if "variable_definitions" in columns and col not in columns["variable_definitions"]:
            op.execute(f"ALTER TABLE variable_definitions ADD COLUMN {col} {ddl}")

    if "evidence_claims" in columns and "supersedes_claim_id" not in columns["evidence_claims"]:
        if bind.dialect.name == "sqlite":
            op.execute("ALTER TABLE evidence_claims ADD COLUMN supersedes_claim_id VARCHAR(120) REFERENCES evidence_claims(claim_id)")
        else:
            op.execute("ALTER TABLE evidence_claims ADD COLUMN supersedes_claim_id VARCHAR(120) REFERENCES evidence_claims(claim_id) ON DELETE RESTRICT")

    if "measurements" in columns and "model_run_id" not in columns["measurements"]:
        if bind.dialect.name == "sqlite":
            op.execute("ALTER TABLE measurements ADD COLUMN model_run_id VARCHAR(120) REFERENCES model_runs(run_id)")
        else:
            op.execute("ALTER TABLE measurements ADD COLUMN model_run_id VARCHAR(120) REFERENCES model_runs(run_id) ON DELETE RESTRICT")

    # New immutable records must also be protected at DB level.
    immutable_tables = ["evidence_sources", "evidence_claims", "model_run_inputs", "model_run_outputs", "model_run_events"]
    if bind.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION medusa_prevent_immutable_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
            END;
            $$ LANGUAGE plpgsql;
        """)
        for table in immutable_tables:
            op.execute(f"""
                CREATE TRIGGER trg_{table}_no_update_delete
                BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation();
            """)
    elif bind.dialect.name == "sqlite":
        for table in immutable_tables:
            op.execute(f"""
                CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update
                BEFORE UPDATE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;
            """)
            op.execute(f"""
                CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete
                BEFORE DELETE ON {table}
                BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;
            """)

    session = Session(bind=bind)
    try:
        for item in MECHANISMS:
            if session.get(MechanismModel, item.code) is None:
                session.add(MechanismModel(
                    mechanism_code=item.code,
                    name=item.name,
                    description=item.description,
                    taxonomy_reference=HALLMARKS_REFERENCE,
                    taxonomy_version="Hallmarks 2023",
                ))
        session.commit()
        seed_core_sources(session)
    finally:
        session.close()


def downgrade():
    bind = op.get_bind()
    immutable_tables = ["evidence_sources", "evidence_claims", "model_run_inputs", "model_run_outputs", "model_run_events"]
    if bind.dialect.name == "postgresql":
        for table in immutable_tables:
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    elif bind.dialect.name == "sqlite":
        for table in immutable_tables:
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
    # Data tables are retained intentionally; destructive downgrades require a separate export/backup procedure.
