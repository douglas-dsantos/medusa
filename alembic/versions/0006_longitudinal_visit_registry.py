"""Add visit registry, missingness records, and measurement replicate metadata.

Revision ID: 0006_longitudinal_visit_registry
Revises: 0005_longitudinal_engine
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0006_longitudinal_visit_registry"
down_revision = "0005_longitudinal_engine"
branch_labels = None
depends_on = None


def _drop_measurement_triggers(bind):
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_measurements_no_update_delete ON measurements")
    elif bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_measurements_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_measurements_no_delete")


def _drop_method_triggers(bind):
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_measurement_methods_no_update_delete ON measurement_methods")
    elif bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_measurement_methods_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_measurement_methods_no_delete")


def _create_immutable_triggers(bind, *, include_missingness: bool = True, include_methods: bool = True):
    tables = ["measurements"]
    if include_missingness:
        tables.append("missingness_records")
    if include_methods:
        tables.append("measurement_methods")
    if bind.dialect.name == "postgresql":
        for table in tables:
            op.execute(f"""
                CREATE TRIGGER trg_{table}_no_update_delete
                BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation();
            """)
    elif bind.dialect.name == "sqlite":
        for table in tables:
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


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if "study_visits" not in existing_tables:
        op.create_table(
            "study_visits",
            sa.Column("visit_id", sa.String(length=120), primary_key=True),
            sa.Column("subject_id", sa.String(length=120), sa.ForeignKey("research_subjects.subject_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("dataset_id", sa.String(length=120), sa.ForeignKey("datasets.dataset_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("visit_code", sa.String(length=80), nullable=False),
            sa.Column("visit_label", sa.String(length=160), nullable=False),
            sa.Column("planned_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("window_start_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("window_end_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("actual_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("visit_status", sa.String(length=20), nullable=False, server_default="planned"),
            sa.Column("missing_reason", sa.String(length=60), nullable=True),
            sa.Column("protocol_version", sa.String(length=80), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("visit_status IN ('planned', 'completed', 'missed', 'cancelled', 'unknown')", name="ck_study_visit_status"),
            sa.CheckConstraint("(window_start_at IS NULL AND window_end_at IS NULL) OR (window_start_at IS NOT NULL AND window_end_at IS NOT NULL AND window_start_at <= window_end_at)", name="ck_study_visit_window"),
            sa.CheckConstraint("missing_reason IS NULL OR missing_reason IN ('not_collected', 'assay_failure', 'participant_unavailable', 'withdrawal', 'administrative', 'unknown')", name="ck_study_visit_missing_reason"),
            sa.CheckConstraint("(visit_status <> 'completed' OR actual_at IS NOT NULL) AND (visit_status NOT IN ('missed', 'cancelled') OR missing_reason IS NOT NULL)", name="ck_study_visit_state_contract"),
            sa.UniqueConstraint("subject_id", "visit_code", name="uq_subject_visit_code"),
        )
    inspector = inspect(bind)
    visit_columns = {column["name"] for column in inspector.get_columns("study_visits")}
    visit_checks = {item.get("name") for item in inspector.get_check_constraints("study_visits")}
    with op.batch_alter_table("study_visits") as batch_op:
        if "window_start_at" not in visit_columns:
            batch_op.add_column(sa.Column("window_start_at", sa.DateTime(timezone=True), nullable=True))
        if "window_end_at" not in visit_columns:
            batch_op.add_column(sa.Column("window_end_at", sa.DateTime(timezone=True), nullable=True))
        if "ck_study_visit_window" not in visit_checks:
            batch_op.create_check_constraint("ck_study_visit_window", "(window_start_at IS NULL AND window_end_at IS NULL) OR (window_start_at IS NOT NULL AND window_end_at IS NOT NULL AND window_start_at <= window_end_at)")
        if "ck_study_visit_missing_reason" not in visit_checks:
            batch_op.create_check_constraint("ck_study_visit_missing_reason", "missing_reason IS NULL OR missing_reason IN ('not_collected', 'assay_failure', 'participant_unavailable', 'withdrawal', 'administrative', 'unknown')")
        if "ck_study_visit_state_contract" not in visit_checks:
            batch_op.create_check_constraint("ck_study_visit_state_contract", "(visit_status <> 'completed' OR actual_at IS NOT NULL) AND (visit_status NOT IN ('missed', 'cancelled') OR missing_reason IS NOT NULL)")

    inspector = inspect(bind)
    if "missingness_records" not in set(inspector.get_table_names()):
        op.create_table(
            "missingness_records",
            sa.Column("missingness_id", sa.String(length=120), primary_key=True),
            sa.Column("visit_id", sa.String(length=120), sa.ForeignKey("study_visits.visit_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("variable_code", sa.String(length=120), sa.ForeignKey("variable_definitions.variable_code", ondelete="RESTRICT"), nullable=True),
            sa.Column("missingness_type", sa.String(length=40), nullable=False),
            sa.Column("recorded_by", sa.String(length=120), nullable=False),
            sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("missingness_type IN ('not_collected', 'assay_failure', 'participant_unavailable', 'withdrawal', 'administrative', 'unknown')", name="ck_missingness_type"),
        )

    inspector = inspect(bind)
    index_names = {item["name"] for item in inspector.get_indexes("study_visits")}
    if "ix_study_visits_subject_planned" not in index_names:
        op.create_index("ix_study_visits_subject_planned", "study_visits", ["subject_id", "planned_at"])
    index_names = {item["name"] for item in inspector.get_indexes("missingness_records")}
    if "ix_missingness_visit_recorded" not in index_names:
        op.create_index("ix_missingness_visit_recorded", "missingness_records", ["visit_id", "recorded_at"])

    inspector = inspect(bind)
    method_columns = {column["name"] for column in inspector.get_columns("measurement_methods")}
    if "method_version" not in method_columns:
        op.add_column("measurement_methods", sa.Column("method_version", sa.String(length=80), nullable=True))

    _drop_measurement_triggers(bind)
    _drop_method_triggers(bind)
    inspector = inspect(bind)
    measurement_columns = {column["name"] for column in inspector.get_columns("measurements")}
    measurement_foreign_keys = inspector.get_foreign_keys("measurements")
    has_visit_fk = any(
        fk.get("constrained_columns") == ["visit_id"] and fk.get("referred_table") == "study_visits"
        for fk in measurement_foreign_keys
    )
    measurement_checks = {item.get("name") for item in inspector.get_check_constraints("measurements")}
    with op.batch_alter_table("measurements") as batch_op:
        if "visit_id" not in measurement_columns:
            batch_op.add_column(sa.Column("visit_id", sa.String(length=120), nullable=True))
        if "replicate_group_id" not in measurement_columns:
            batch_op.add_column(sa.Column("replicate_group_id", sa.String(length=120), nullable=True))
        if "replicate_type" not in measurement_columns:
            batch_op.add_column(sa.Column("replicate_type", sa.String(length=20), nullable=True))
        if not has_visit_fk:
            batch_op.create_foreign_key("fk_measurements_visit_id", "study_visits", ["visit_id"], ["visit_id"], ondelete="RESTRICT")
        if "ck_measurement_replicate_type" not in measurement_checks:
            batch_op.create_check_constraint("ck_measurement_replicate_type", "replicate_type IS NULL OR replicate_type IN ('technical', 'biological', 'unspecified')")
        if "ck_measurement_replicate_group_type" not in measurement_checks:
            batch_op.create_check_constraint("ck_measurement_replicate_group_type", "replicate_group_id IS NULL OR replicate_type IS NOT NULL")
    inspector = inspect(bind)
    measurement_indexes = {item["name"] for item in inspector.get_indexes("measurements")}
    if "ix_measurements_visit_id" not in measurement_indexes:
        op.create_index("ix_measurements_visit_id", "measurements", ["visit_id"])
    _create_immutable_triggers(bind)


def downgrade():
    bind = op.get_bind()
    _drop_measurement_triggers(bind)
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_missingness_records_no_update_delete ON missingness_records")
    elif bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_missingness_records_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_missingness_records_no_delete")
    _drop_method_triggers(bind)

    inspector = inspect(bind)
    measurement_indexes = {item["name"] for item in inspector.get_indexes("measurements")}
    if "ix_measurements_visit_id" in measurement_indexes:
        op.drop_index("ix_measurements_visit_id", table_name="measurements")

    measurement_checks = {item.get("name") for item in inspector.get_check_constraints("measurements")}
    visit_fks = [
        fk for fk in inspector.get_foreign_keys("measurements")
        if fk.get("constrained_columns") == ["visit_id"] and fk.get("referred_table") == "study_visits"
    ]
    naming_convention = {"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}
    batch_kwargs = {"naming_convention": naming_convention} if bind.dialect.name == "sqlite" else {}
    with op.batch_alter_table("measurements", **batch_kwargs) as batch_op:
        if "ck_measurement_replicate_group_type" in measurement_checks:
            batch_op.drop_constraint("ck_measurement_replicate_group_type", type_="check")
        if "ck_measurement_replicate_type" in measurement_checks:
            batch_op.drop_constraint("ck_measurement_replicate_type", type_="check")
        for fk in visit_fks:
            fk_name = fk.get("name")
            if fk_name:
                batch_op.drop_constraint(fk_name, type_="foreignkey")
            elif bind.dialect.name == "sqlite":
                batch_op.drop_constraint("fk_measurements_visit_id_study_visits", type_="foreignkey")
        measurement_columns = {column["name"] for column in inspector.get_columns("measurements")}
        if "replicate_type" in measurement_columns:
            batch_op.drop_column("replicate_type")
        if "replicate_group_id" in measurement_columns:
            batch_op.drop_column("replicate_group_id")
        if "visit_id" in measurement_columns:
            batch_op.drop_column("visit_id")

    inspector = inspect(bind)
    method_columns = {column["name"] for column in inspector.get_columns("measurement_methods")}
    if "method_version" in method_columns:
        with op.batch_alter_table("measurement_methods") as batch_op:
            batch_op.drop_column("method_version")

    inspector = inspect(bind)
    if "missingness_records" in set(inspector.get_table_names()):
        missing_indexes = {item["name"] for item in inspector.get_indexes("missingness_records")}
        if "ix_missingness_visit_recorded" in missing_indexes:
            op.drop_index("ix_missingness_visit_recorded", table_name="missingness_records")
        op.drop_table("missingness_records")

    inspector = inspect(bind)
    if "study_visits" in set(inspector.get_table_names()):
        visit_indexes = {item["name"] for item in inspector.get_indexes("study_visits")}
        if "ix_study_visits_subject_planned" in visit_indexes:
            op.drop_index("ix_study_visits_subject_planned", table_name="study_visits")
        visit_checks = {item.get("name") for item in inspector.get_check_constraints("study_visits")}
        with op.batch_alter_table("study_visits") as batch_op:
            for check_name in ("ck_study_visit_state_contract", "ck_study_visit_missing_reason", "ck_study_visit_window"):
                if check_name in visit_checks:
                    batch_op.drop_constraint(check_name, type_="check")
            visit_columns = {column["name"] for column in inspector.get_columns("study_visits")}
            if "window_end_at" in visit_columns:
                batch_op.drop_column("window_end_at")
            if "window_start_at" in visit_columns:
                batch_op.drop_column("window_start_at")
        op.drop_table("study_visits")

    _create_immutable_triggers(bind, include_missingness=False, include_methods=False)
