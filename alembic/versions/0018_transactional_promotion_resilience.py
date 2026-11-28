"""Transactional promotion resilience: idempotency keys and operational leases.

Revision ID: 0018_transactional_promotion_resilience
Revises: 0017_promotion_execution_ledger
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0018_transactional_promotion_resilience"
down_revision = "0017_promotion_execution_ledger"
branch_labels = None
depends_on = None


def _immutable_trigger_name(table: str) -> str:
    if table == "biological_network_promotion_execution_idempotency":
        return "trg_biopromo_idempotency_no_update_delete"
    return f"trg_{table}_no_update_delete"


def _immutable_trigger(table: str):
    bind = op.get_bind()
    trg_name = _immutable_trigger_name(table)
    if bind.dialect.name == "sqlite":
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
        op.execute(f"CREATE TRIGGER IF NOT EXISTS trg_{table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END")
    elif bind.dialect.name == "postgresql":
        op.execute(f"CREATE TRIGGER {trg_name} BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()")


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    idempotency = "biological_network_promotion_execution_idempotency"
    if idempotency not in tables:
        op.create_table(
            idempotency,
            sa.Column("idempotency_key", sa.String(200), primary_key=True),
            sa.Column("plan_id", sa.String(120), sa.ForeignKey("biological_network_promotion_execution_plans.plan_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("execution_id", sa.String(120), nullable=False, unique=True),
            sa.Column("request_digest", sa.String(64), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_biopromo_idempotency_plan_created", idempotency, ["plan_id", "created_at"])
    _immutable_trigger(idempotency)

    leases = "biological_network_promotion_execution_leases"
    if leases not in tables:
        op.create_table(
            leases,
            sa.Column("plan_id", sa.String(120), sa.ForeignKey("biological_network_promotion_execution_plans.plan_id", ondelete="RESTRICT"), primary_key=True),
            sa.Column("execution_id", sa.String(120), nullable=False, unique=True),
            sa.Column("idempotency_key", sa.String(200), sa.ForeignKey(f"{idempotency}.idempotency_key", ondelete="RESTRICT"), nullable=False),
            sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_biopromo_lease_expiry", leases, ["lease_expires_at"])


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    leases = "biological_network_promotion_execution_leases"
    if leases in tables:
        op.drop_index("ix_biopromo_lease_expiry", table_name=leases)
        op.drop_table(leases)
    idempotency = "biological_network_promotion_execution_idempotency"
    if idempotency in tables:
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{idempotency}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{idempotency}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS {_immutable_trigger_name(idempotency)} ON {idempotency}")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{idempotency}_no_update_delete ON {idempotency}")
        op.drop_index("ix_biopromo_idempotency_plan_created", table_name=idempotency)
        op.drop_table(idempotency)
