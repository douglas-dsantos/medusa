"""Operational SLO policies, backup schedules and alert delivery outbox.

Revision ID: 0020_operational_slos_alerts_backup_policies
Revises: 0019_operational_observability_checks
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0020_operational_slos_alerts_backup_policies"
down_revision = "0019_operational_observability_checks"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())

    table = "biological_operational_slo_policies"
    if table not in tables:
        op.create_table(
            table,
            sa.Column("policy_id", sa.String(80), primary_key=True),
            sa.Column("window_hours", sa.Integer(), nullable=False),
            sa.Column("promotion_success_target", sa.Float(), nullable=False),
            sa.Column("p95_duration_target_seconds", sa.Float(), nullable=False),
            sa.Column("backup_max_age_hours", sa.Integer(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("updated_by", sa.String(120), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("window_hours BETWEEN 1 AND 720", name="ck_bio_slo_window"),
            sa.CheckConstraint("promotion_success_target >= 0 AND promotion_success_target <= 1", name="ck_bio_slo_success_target"),
            sa.CheckConstraint("p95_duration_target_seconds > 0", name="ck_bio_slo_p95_target"),
            sa.CheckConstraint("backup_max_age_hours BETWEEN 1 AND 8760", name="ck_bio_slo_backup_age"),
        )

    table = "biological_backup_policies"
    if table not in tables:
        op.create_table(
            table,
            sa.Column("policy_id", sa.String(120), primary_key=True),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("interval_hours", sa.Integer(), nullable=False),
            sa.Column("retention_count", sa.Integer(), nullable=False),
            sa.Column("backup_dir", sa.String(500), nullable=False),
            sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_run_at", sa.DateTime(timezone=True)),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("updated_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("interval_hours BETWEEN 1 AND 8760", name="ck_bio_backup_interval"),
            sa.CheckConstraint("retention_count BETWEEN 1 AND 1000", name="ck_bio_backup_retention"),
        )
        op.create_index("ix_bio_backup_policy_due", table, ["enabled", "next_run_at"])

    table = "biological_backup_runs"
    if table not in tables:
        op.create_table(
            table,
            sa.Column("run_id", sa.String(120), primary_key=True),
            sa.Column("policy_id", sa.String(120), sa.ForeignKey("biological_backup_policies.policy_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True)),
            sa.Column("backup_file", sa.String(500)),
            sa.Column("manifest_file", sa.String(500)),
            sa.Column("sha256", sa.String(64)),
            sa.Column("size_bytes", sa.Integer()),
            sa.Column("report_json", sa.JSON(), nullable=False),
            sa.Column("error_message", sa.String(1000)),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.CheckConstraint("status IN ('started','succeeded','failed')", name="ck_bio_backup_run_status"),
        )
        op.create_index("ix_bio_backup_run_policy_started", table, ["policy_id", "started_at"])

    table = "biological_alert_outbox"
    if table not in tables:
        op.create_table(
            table,
            sa.Column("alert_id", sa.String(120), primary_key=True),
            sa.Column("alert_code", sa.String(120), nullable=False),
            sa.Column("severity", sa.String(20), nullable=False),
            sa.Column("resource_id", sa.String(200), nullable=False),
            sa.Column("dedupe_key", sa.String(64), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("attempt_count", sa.Integer(), nullable=False),
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
            sa.Column("delivered_at", sa.DateTime(timezone=True)),
            sa.Column("last_error", sa.String(1000)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("severity IN ('info','warning','critical')", name="ck_bio_alert_severity"),
            sa.CheckConstraint("status IN ('pending','sent','failed','suppressed')", name="ck_bio_alert_status"),
            sa.CheckConstraint("attempt_count BETWEEN 0 AND 20", name="ck_bio_alert_attempts"),
            sa.UniqueConstraint("dedupe_key", name="uq_bio_alert_dedupe_key"),
        )
        op.create_index("ix_bio_alert_outbox_delivery", table, ["status", "next_attempt_at"])


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    for table, index in [
        ("biological_alert_outbox", "ix_bio_alert_outbox_delivery"),
        ("biological_backup_runs", "ix_bio_backup_run_policy_started"),
        ("biological_backup_policies", "ix_bio_backup_policy_due"),
    ]:
        if table in tables:
            existing_indexes = {x["name"] for x in inspect(bind).get_indexes(table)}
            if index in existing_indexes:
                op.drop_index(index, table_name=table)
            op.drop_table(table)
    if "biological_operational_slo_policies" in tables:
        op.drop_table("biological_operational_slo_policies")
