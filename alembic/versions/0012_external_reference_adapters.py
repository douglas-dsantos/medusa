"""External reference API snapshots and version-aware fetch history.

Revision ID: 0012_external_reference_adapters
Revises: 0011_ontology_aware_identity
"""
from alembic import op
from sqlalchemy import inspect
import sqlalchemy as sa

revision = "0012_external_reference_adapters"
down_revision = "0011_ontology_aware_identity"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "biological_external_reference_fetches" not in set(inspect(bind).get_table_names()):
        op.create_table(
            "biological_external_reference_fetches",
            sa.Column("fetch_id", sa.String(120), primary_key=True),
            sa.Column("source_catalog", sa.String(30), nullable=False),
            sa.Column("query_type", sa.String(30), nullable=False),
            sa.Column("query_value", sa.String(200), nullable=False),
            sa.Column("requested_uri", sa.String(1000), nullable=False),
            sa.Column("request_digest", sa.String(64), nullable=False),
            sa.Column("fetch_status", sa.String(30), nullable=False),
            sa.Column("http_status", sa.Integer()),
            sa.Column("source_release", sa.String(120), nullable=False),
            sa.Column("source_release_date", sa.String(80)),
            sa.Column("response_count", sa.Integer(), nullable=False),
            sa.Column("response_digest", sa.String(64)),
            sa.Column("response_json", sa.JSON()),
            sa.Column("error_code", sa.String(60)),
            sa.Column("error_summary", sa.String(1000)),
            sa.Column("retry_after", sa.String(120)),
            sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("requested_by", sa.String(120), nullable=False),
            sa.CheckConstraint("source_catalog IN ('hgnc','uniprot','reactome')", name="ck_external_fetch_catalog"),
            sa.CheckConstraint("fetch_status IN ('success','not_found','rate_limited','source_error','invalid_response','timeout','too_large')", name="ck_external_fetch_status"),
            sa.CheckConstraint("response_count >= 0", name="ck_external_fetch_response_count"),
        )
        op.create_index(
            "ix_external_fetch_lookup", "biological_external_reference_fetches",
            ["source_catalog", "query_type", "query_value", "fetched_at"],
        )
        op.create_index("ix_external_fetch_digest", "biological_external_reference_fetches", ["response_digest"])

    table = "biological_external_reference_fetches"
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


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_biological_external_reference_fetches_no_update")
        op.execute("DROP TRIGGER IF EXISTS trg_biological_external_reference_fetches_no_delete")
    elif bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_biological_external_reference_fetches_no_update_delete ON biological_external_reference_fetches")
    op.drop_index("ix_external_fetch_digest", table_name="biological_external_reference_fetches")
    op.drop_index("ix_external_fetch_lookup", table_name="biological_external_reference_fetches")
    op.drop_table("biological_external_reference_fetches")
