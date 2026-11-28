"""Promotion execution plans and append-only execution ledger.

Revision ID: 0017_promotion_execution_ledger
Revises: 0016_promotion_readiness_gate
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0017_promotion_execution_ledger"
down_revision = "0016_promotion_readiness_gate"
branch_labels = None
depends_on = None


def _immutable_triggers(table: str):
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
    elif bind.dialect.name == "postgresql":
        op.execute(f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()")


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    plans = "biological_network_promotion_execution_plans"
    if plans not in tables:
        op.create_table(
            plans,
            sa.Column("plan_id", sa.String(120), primary_key=True),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("evaluation_id", sa.String(120), sa.ForeignKey("biological_network_promotion_readiness_evaluations.evaluation_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("evaluation_digest", sa.String(64), nullable=False),
            sa.Column("source_payload_digest", sa.String(64), nullable=False),
            sa.Column("mapping_ids", sa.JSON(), nullable=False),
            sa.Column("mapping_count", sa.Integer(), nullable=False),
            sa.Column("plan_digest", sa.String(64), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("mapping_count >= 1 AND mapping_count <= 500", name="ck_biopromo_plan_count"),
        )
        op.create_index("ix_biopromo_plan_import_created", plans, ["import_id", "created_at"])
    _immutable_triggers(plans)

    events = "biological_network_promotion_execution_events"
    if events not in tables:
        op.create_table(
            events,
            sa.Column("event_id", sa.String(160), primary_key=True),
            sa.Column("execution_id", sa.String(120), nullable=False),
            sa.Column("plan_id", sa.String(120), sa.ForeignKey(f"{plans}.plan_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("import_id", sa.String(120), sa.ForeignKey("biological_network_import_batches.import_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("sequence_no", sa.Integer(), nullable=False),
            sa.Column("event_type", sa.String(40), nullable=False),
            sa.Column("event_payload", sa.JSON(), nullable=False),
            sa.Column("previous_event_digest", sa.String(64)),
            sa.Column("event_digest", sa.String(64), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("sequence_no >= 1", name="ck_biopromo_event_sequence"),
            sa.CheckConstraint("event_type IN ('started','item_promoted','completed','blocked','failed','reconciled_completed','reconciled_no_mutation','reconciled_partial')", name="ck_biopromo_event_type"),
            sa.UniqueConstraint("execution_id", "sequence_no", name="uq_biopromo_event_execution_sequence"),
        )
        op.create_index("ix_biopromo_event_execution", events, ["execution_id", "sequence_no"])
        op.create_index("ix_biopromo_event_plan", events, ["plan_id", "created_at"])
    _immutable_triggers(events)


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    for table in ("biological_network_promotion_execution_events", "biological_network_promotion_execution_plans"):
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    events = "biological_network_promotion_execution_events"
    if events in tables:
        op.drop_index("ix_biopromo_event_plan", table_name=events)
        op.drop_index("ix_biopromo_event_execution", table_name=events)
        op.drop_table(events)
    plans = "biological_network_promotion_execution_plans"
    if plans in tables:
        op.drop_index("ix_biopromo_plan_import_created", table_name=plans)
        op.drop_table(plans)
