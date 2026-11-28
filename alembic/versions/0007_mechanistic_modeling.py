"""Add versioned mechanistic model definitions and immutable ODE runs.

Revision ID: 0007_mechanistic_modeling
Revises: 0006_longitudinal_visit_registry
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0007_mechanistic_modeling"
down_revision = "0006_longitudinal_visit_registry"
branch_labels = None
depends_on = None


def _create_triggers(bind, table_names):
    if bind.dialect.name == "postgresql":
        for table in table_names:
            op.execute(f"""
                CREATE TRIGGER trg_{table}_no_update_delete
                BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation();
            """)
    elif bind.dialect.name == "sqlite":
        for table in table_names:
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


def _drop_triggers(bind, table_names):
    for table in table_names:
        if bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
        elif bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")


def upgrade():
    # Revision 0001 currently calls Base.metadata.create_all(). Because model classes
    # are loaded from the current source tree, fresh databases may already contain
    # these tables before this revision is reached. Make the migration idempotent.
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    if "mechanistic_models" not in existing:
        op.create_table(
            "mechanistic_models",
            sa.Column("model_id", sa.String(length=120), primary_key=True),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("version", sa.String(length=80), nullable=False),
            sa.Column("purpose", sa.String(length=500), nullable=False),
            sa.Column("definition_json", sa.JSON(), nullable=False),
            sa.Column("definition_digest", sa.String(length=64), nullable=False, unique=True),
            sa.Column("linked_mechanism_codes", sa.JSON(), nullable=False),
            sa.Column("engine_version", sa.String(length=40), nullable=False),
            sa.Column("created_by", sa.String(length=120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("name", "version", name="uq_mechanistic_model_name_version"),
        )
    existing = set(inspect(bind).get_table_names())
    if "mechanistic_runs" not in existing:
        op.create_table(
            "mechanistic_runs",
            sa.Column("run_id", sa.String(length=120), primary_key=True),
            sa.Column("model_id", sa.String(length=120), sa.ForeignKey("mechanistic_models.model_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("dataset_id", sa.String(length=120), sa.ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("initial_conditions", sa.JSON(), nullable=False),
            sa.Column("parameter_values", sa.JSON(), nullable=False),
            sa.Column("timepoints", sa.JSON(), nullable=False),
            sa.Column("run_parameters", sa.JSON(), nullable=False),
            sa.Column("result_payload", sa.JSON(), nullable=False),
            sa.Column("input_digest", sa.String(length=64), nullable=False),
            sa.Column("result_digest", sa.String(length=64), nullable=False),
            sa.Column("requested_by", sa.String(length=120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    inspector = inspect(bind)
    model_indexes = {item["name"] for item in inspector.get_indexes("mechanistic_models")}
    if "ix_mechanistic_models_created" not in model_indexes:
        op.create_index("ix_mechanistic_models_created", "mechanistic_models", ["created_at"])
    run_indexes = {item["name"] for item in inspect(bind).get_indexes("mechanistic_runs")}
    if "ix_mechanistic_runs_model_created" not in run_indexes:
        op.create_index("ix_mechanistic_runs_model_created", "mechanistic_runs", ["model_id", "created_at"])
    if "ix_mechanistic_runs_dataset_created" not in run_indexes:
        op.create_index("ix_mechanistic_runs_dataset_created", "mechanistic_runs", ["dataset_id", "created_at"])
    _create_triggers(bind, ("mechanistic_models", "mechanistic_runs"))


def downgrade():
    bind = op.get_bind()
    _drop_triggers(bind, ("mechanistic_runs", "mechanistic_models"))
    op.drop_index("ix_mechanistic_runs_dataset_created", table_name="mechanistic_runs")
    op.drop_index("ix_mechanistic_runs_model_created", table_name="mechanistic_runs")
    op.drop_table("mechanistic_runs")
    op.drop_index("ix_mechanistic_models_created", table_name="mechanistic_models")
    op.drop_table("mechanistic_models")
