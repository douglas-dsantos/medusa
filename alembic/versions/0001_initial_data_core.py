"""Initial MEDUSA Data Core schema.

Revision ID: 0001_initial_data_core
Revises:
"""
from alembic import op
from sqlalchemy.orm import Session

from medusa.database import Base
from medusa.domain import models  # noqa: F401
from medusa.domain.catalog import DOMAINS
from medusa.domain.models import BiologicalDomainModel

revision = "0001_initial_data_core"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

    session = Session(bind=bind)
    try:
        for domain in DOMAINS:
            if session.get(BiologicalDomainModel, domain.id) is None:
                session.add(BiologicalDomainModel(
                    domain_id=domain.id,
                    name=domain.name,
                    category=domain.category,
                    description=domain.description,
                ))
        session.commit()
    finally:
        session.close()

    if bind.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION medusa_prevent_immutable_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION '% is append-only', TG_TABLE_NAME;
            END;
            $$ LANGUAGE plpgsql;
        """)
        for table in ("audit_events", "measurements", "measurement_lineage"):
            op.execute(f"""
                CREATE TRIGGER trg_{table}_no_update_delete
                BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation();
            """)
    elif bind.dialect.name == "sqlite":
        for table in ("audit_events", "measurements", "measurement_lineage"):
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


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in ("audit_events", "measurements", "measurement_lineage"):
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        op.execute("DROP FUNCTION IF EXISTS medusa_prevent_immutable_mutation()")
    elif bind.dialect.name == "sqlite":
        for table in ("audit_events", "measurements", "measurement_lineage"):
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
    Base.metadata.drop_all(bind=bind)
