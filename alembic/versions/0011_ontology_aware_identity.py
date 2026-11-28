"""Ontology-aware identifier namespaces, taxonomy, synonyms and xref validation.

Revision ID: 0011_ontology_aware_identity
Revises: 0010_curated_import_mapping_lineage
"""
from alembic import op
from datetime import datetime, timezone
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0011_ontology_aware_identity"
down_revision = "0010_curated_import_mapping_lineage"
branch_labels = None
depends_on = None


def _tables(bind):
    return set(inspect(bind).get_table_names())


def _immutable_triggers(bind, tables):
    for table in tables:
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
    existing = _tables(bind)

    if "biological_identifier_namespaces" not in existing:
        op.create_table(
            "biological_identifier_namespaces",
            sa.Column("prefix", sa.String(60), primary_key=True),
            sa.Column("namespace_name", sa.String(160), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("accession_pattern", sa.String(500), nullable=False),
            sa.Column("allowed_node_types", sa.JSON(), nullable=False),
            sa.Column("case_sensitive", sa.Boolean(), nullable=False),
            sa.Column("taxon_scope_id", sa.String(30)),
            sa.Column("uri_pattern", sa.String(1000)),
            sa.Column("registry_status", sa.String(20), nullable=False),
            sa.Column("source_reference", sa.String(1000), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("registry_status IN ('provisional','active','deprecated')", name="ck_bionamespace_status"),
            sa.CheckConstraint("length(prefix) >= 1", name="ck_bionamespace_prefix_nonempty"),
        )

    existing = _tables(bind)
    if "biological_entity_identifiers" not in existing:
        op.create_table(
            "biological_entity_identifiers",
            sa.Column("identifier_id", sa.String(120), primary_key=True),
            sa.Column("node_id", sa.String(120), sa.ForeignKey("biological_network_nodes.node_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("namespace_prefix", sa.String(60), sa.ForeignKey("biological_identifier_namespaces.prefix", ondelete="RESTRICT"), nullable=False),
            sa.Column("accession", sa.String(300), nullable=False),
            sa.Column("canonical_curie", sa.String(400), nullable=False, unique=True),
            sa.Column("source_reference", sa.String(1000), nullable=False),
            sa.Column("source_release", sa.String(120)),
            sa.Column("assertion_basis", sa.String(30), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("namespace_prefix", "accession", name="uq_bioidentifier_namespace_accession"),
        )
        op.create_index("ix_bioidentifier_node", "biological_entity_identifiers", ["node_id", "created_at"])

    existing = _tables(bind)
    if "biological_taxa" not in existing:
        op.create_table(
            "biological_taxa",
            sa.Column("taxon_id", sa.String(30), primary_key=True),
            sa.Column("scientific_name", sa.String(300), nullable=False),
            sa.Column("rank", sa.String(80), nullable=False),
            sa.Column("parent_taxon_id", sa.String(30), sa.ForeignKey("biological_taxa.taxon_id", ondelete="RESTRICT")),
            sa.Column("source_release", sa.String(120), nullable=False),
            sa.Column("source_reference", sa.String(1000), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("length(taxon_id) >= 1", name="ck_biotaxon_id_nonempty"),
        )
        op.create_index("ix_biotaxon_name", "biological_taxa", ["scientific_name"])

    existing = _tables(bind)
    if "biological_entity_synonyms" not in existing:
        op.create_table(
            "biological_entity_synonyms",
            sa.Column("synonym_id", sa.String(120), primary_key=True),
            sa.Column("node_id", sa.String(120), sa.ForeignKey("biological_network_nodes.node_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("synonym", sa.String(300), nullable=False),
            sa.Column("synonym_type", sa.String(20), nullable=False),
            sa.Column("language_code", sa.String(20), nullable=False),
            sa.Column("taxon_id", sa.String(30), sa.ForeignKey("biological_taxa.taxon_id", ondelete="RESTRICT")),
            sa.Column("source_reference", sa.String(1000), nullable=False),
            sa.Column("created_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("synonym_type IN ('exact','related','broad','narrow')", name="ck_biosynonym_type"),
        )
        op.create_index("ix_biosynonym_node", "biological_entity_synonyms", ["node_id", "created_at"])

    existing = _tables(bind)
    if "biological_entity_synonym_reviews" not in existing:
        op.create_table(
            "biological_entity_synonym_reviews",
            sa.Column("review_id", sa.String(120), primary_key=True),
            sa.Column("synonym_id", sa.String(120), sa.ForeignKey("biological_entity_synonyms.synonym_id", ondelete="RESTRICT"), nullable=False),
            sa.Column("decision", sa.String(20), nullable=False),
            sa.Column("rationale", sa.Text(), nullable=False),
            sa.Column("reviewed_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("decision IN ('accept','reject','request_changes')", name="ck_biosynonym_review_decision"),
        )
        op.create_index("ix_biosynonym_review_synonym", "biological_entity_synonym_reviews", ["synonym_id", "created_at"])

    existing = _tables(bind)
    if "biological_identifier_validations" not in existing:
        op.create_table(
            "biological_identifier_validations",
            sa.Column("validation_id", sa.String(120), primary_key=True),
            sa.Column("raw_identifier", sa.String(500), nullable=False),
            sa.Column("canonical_curie", sa.String(400)),
            sa.Column("namespace_prefix", sa.String(60)),
            sa.Column("accession", sa.String(300)),
            sa.Column("requested_node_type", sa.String(30)),
            sa.Column("requested_taxon_id", sa.String(30)),
            sa.Column("validation_status", sa.String(30), nullable=False),
            sa.Column("candidate_node_ids", sa.JSON(), nullable=False),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("requested_by", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("validation_status IN ('matched','not_found','unknown_namespace','invalid_curie','invalid_accession','incompatible_node_type','incompatible_taxon','taxon_unverified','ambiguous','duplicate_conflict')", name="ck_bioidentifier_validation_status"),
        )
        op.create_index("ix_bioidentifier_validation_created", "biological_identifier_validations", ["created_at"])

    # These starter namespace profiles are intentionally provisional. Their
    # regular expressions validate accession shape only; they do not prove that
    # an accession exists in the external resource or that a match is biological.
    namespace_table = sa.table(
        "biological_identifier_namespaces",
        sa.column("prefix", sa.String), sa.column("namespace_name", sa.String),
        sa.column("description", sa.String), sa.column("accession_pattern", sa.String),
        sa.column("allowed_node_types", sa.JSON), sa.column("case_sensitive", sa.Boolean),
        sa.column("taxon_scope_id", sa.String), sa.column("uri_pattern", sa.String),
        sa.column("registry_status", sa.String),
        sa.column("source_reference", sa.String), sa.column("created_by", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    starter = [
        ("hgnc", "HGNC gene identifiers", "Human gene identifiers; accession format only, with human taxon scope.", r"^[0-9]+$", ["gene"], True, "9606", "https://identifiers.org/hgnc:{accession}"),
        ("uniprot", "UniProtKB accessions", "Protein accession shape profile; verify against the selected UniProt release.", r"^(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9]([A-Z][A-Z0-9]{2}[0-9]){1,2})$", ["protein"], True, None, None),
        ("ensembl", "Ensembl gene identifiers", "Ensembl gene stable identifier shape profile; transcript/protein identifiers are excluded.", r"^ENS[A-Z0-9]*G[0-9]+(?:\.[0-9]+)?$", ["gene"], True, None, "https://www.ensembl.org/id/{accession}"),
        ("go", "Gene Ontology terms", "Recognizes the GO accession shape only. Branch/aspect validation is not implemented, so no MEDUSA node type is allowed by this starter profile.", r"^[0-9]{7}$", [], True, None, None),
        ("chebi", "ChEBI identifiers", "Recognizes chemical entity accession shape only; chemical role/subclass mapping is not configured.", r"^[0-9]+$", [], True, None, None),
        ("reactome", "Reactome stable identifiers", "Recognizes pathway/reaction accession shape only; pathway/reaction class mapping is not configured.", r"^R-[A-Z]{3}-[0-9]+$", [], True, None, None),
    ]
    present = set(bind.execute(sa.text("SELECT prefix FROM biological_identifier_namespaces")).scalars().all())
    rows = []
    for prefix, name, desc, pattern, types, case_sensitive, taxon_scope_id, uri_pattern in starter:
        if prefix not in present:
            rows.append({
                "prefix": prefix, "namespace_name": name, "description": desc,
                "accession_pattern": pattern, "allowed_node_types": types,
                "case_sensitive": case_sensitive, "taxon_scope_id": taxon_scope_id,
                "uri_pattern": uri_pattern,
                "registry_status": "provisional",
                "source_reference": "https://docs.identifiers.org/pages/identification_scheme.html",
                "created_by": "medusa-migration-0011",
                "created_at": datetime.now(timezone.utc),
            })
    if rows:
        op.bulk_insert(namespace_table, rows)

    # Repair a historical V3.7 SQLite schema drift: databases where the
    # lineage table pre-dated the named UNIQUE constraint must receive it here.
    lineage_triggers_dropped = False
    if "biological_network_provenance_lineage" in _tables(bind):
        unique_names = {item.get("name") for item in inspect(bind).get_unique_constraints("biological_network_provenance_lineage")}
        if "uq_biolineage_mapping" not in unique_names:
            duplicate = bind.execute(sa.text(
                "SELECT mapping_id FROM biological_network_provenance_lineage "
                "GROUP BY mapping_id HAVING COUNT(*) > 1 LIMIT 1"
            )).first()
            if duplicate:
                raise RuntimeError("Cannot repair V3.7 lineage uniqueness: duplicate mapping_id exists")
            if bind.dialect.name == "sqlite":
                op.execute("DROP TRIGGER IF EXISTS trg_biological_network_provenance_lineage_no_update")
                op.execute("DROP TRIGGER IF EXISTS trg_biological_network_provenance_lineage_no_delete")
                with op.batch_alter_table("biological_network_provenance_lineage") as batch_op:
                    batch_op.create_unique_constraint("uq_biolineage_mapping", ["mapping_id"])
                lineage_triggers_dropped = True
            elif bind.dialect.name == "postgresql":
                op.execute("DROP TRIGGER IF EXISTS trg_biological_network_provenance_lineage_no_update_delete ON biological_network_provenance_lineage")
                op.create_unique_constraint("uq_biolineage_mapping", "biological_network_provenance_lineage", ["mapping_id"])
                lineage_triggers_dropped = True

    _immutable_triggers(bind, (
        "biological_identifier_namespaces", "biological_entity_identifiers",
        "biological_taxa", "biological_entity_synonyms",
        "biological_entity_synonym_reviews", "biological_identifier_validations",
    ))
    if lineage_triggers_dropped:
        _immutable_triggers(bind, ("biological_network_provenance_lineage",))


def downgrade():
    bind = op.get_bind()
    tables = (
        "biological_identifier_validations", "biological_entity_synonym_reviews",
        "biological_entity_synonyms", "biological_taxa",
        "biological_entity_identifiers", "biological_identifier_namespaces",
    )
    for table in tables:
        if bind.dialect.name == "sqlite":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update")
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_delete")
        elif bind.dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_no_update_delete ON {table}")
    for table in tables:
        if table in _tables(bind):
            op.drop_table(table)
