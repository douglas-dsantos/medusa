"""Versioned data contracts, classification attestations and governance assessments.

Revision ID: 0022_scientific_platform_governance
Revises: 0021_operational_capacity_assessments
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0022_scientific_platform_governance"
down_revision = "0021_operational_capacity_assessments"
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
        op.execute(
            f"CREATE TRIGGER trg_{table}_no_update_delete BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION medusa_prevent_immutable_mutation()"
        )


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())

    table = "biological_data_contracts"
    if table not in tables:
        op.create_table(
            table,
            sa.Column("contract_id", sa.String(120), primary_key=True),
            sa.Column("resource_type", sa.String(80), nullable=False),
            sa.Column("contract_version", sa.String(40), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("contract_digest", sa.String(64), nullable=False),
            sa.Column("contract_json", sa.JSON(), nullable=False),
            sa.Column("supersedes_contract_id", sa.String(120),
                      sa.ForeignKey("biological_data_contracts.contract_id", ondelete="RESTRICT")),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("status IN ('draft','active','deprecated')", name="ck_bio_data_contract_status"),
            sa.UniqueConstraint("resource_type", "contract_version", name="uq_bio_data_contract_resource_version"),
        )
        op.create_index("ix_bio_data_contract_resource_created", table, ["resource_type", "created_at"])
    _immutable_triggers(table)

    table = "biological_data_classifications"
    if table not in tables:
        op.create_table(
            table,
            sa.Column("classification_id", sa.String(120), primary_key=True),
            sa.Column("resource_type", sa.String(80), nullable=False),
            sa.Column("resource_id", sa.String(160), nullable=False),
            sa.Column("classification", sa.String(40), nullable=False),
            sa.Column("access_status", sa.String(20), nullable=False),
            sa.Column("basis", sa.String(80), nullable=False),
            sa.Column("rationale", sa.Text(), nullable=False),
            sa.Column("license_reference", sa.String(1000)),
            sa.Column("authorization_reference", sa.String(1000)),
            sa.Column("governance_reference", sa.String(1000)),
            sa.Column("terms_reviewed", sa.Boolean(), nullable=False),
            sa.Column("supersedes_classification_id", sa.String(120),
                      sa.ForeignKey("biological_data_classifications.classification_id", ondelete="RESTRICT")),
            sa.Column("declared_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("classification IN ('synthetic','public_authorized','restricted_pseudonymized')", name="ck_bio_data_classification_type"),
            sa.CheckConstraint("access_status IN ('pending','approved','denied')", name="ck_bio_data_classification_access"),
        )
        op.create_index("ix_bio_data_classification_resource", table,
                        ["resource_type", "resource_id", "created_at"])
    _immutable_triggers(table)

    table = "biological_governance_assessments"
    if table not in tables:
        op.create_table(
            table,
            sa.Column("assessment_id", sa.String(120), primary_key=True),
            sa.Column("status", sa.String(30), nullable=False),
            sa.Column("report_digest", sa.String(64), nullable=False),
            sa.Column("report_json", sa.JSON(), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("status IN ('pass','warning','fail','insufficient_data')", name="ck_bio_governance_assessment_status"),
        )
        op.create_index("ix_bio_governance_assessment_created", table, ["created_at"])
    _immutable_triggers(table)


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    for table in (
        "biological_data_contracts",
        "biological_data_classifications",
        "biological_governance_assessments",
    ):
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    for table, index in (
        ("biological_governance_assessments", "ix_bio_governance_assessment_created"),
        ("biological_data_classifications", "ix_bio_data_classification_resource"),
        ("biological_data_contracts", "ix_bio_data_contract_resource_created"),
    ):
        if table in tables:
            indexes = {item["name"] for item in inspect(bind).get_indexes(table)}
            if index in indexes:
                op.drop_index(index, table_name=table)
            op.drop_table(table)
