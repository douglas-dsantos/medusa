from medusa.api.main import app
from medusa.security import Actor, get_current_actor


def _node(client, node_id="IDENTITY-GENE-001", *, node_type="gene", taxon_id="9606", identifiers=None):
    response = client.post("/biological-network/nodes", json={
        "node_id": node_id,
        "label": "Synthetic identity test gene",
        "node_type": node_type,
        "organism_code": "synthetic_fixture",
        "taxon_id": taxon_id,
        "identifiers": identifiers or [],
        "synthetic": True,
    })
    assert response.status_code == 201, response.text
    return response.json()


def _curator(username="identity-curator"):
    app.dependency_overrides[get_current_actor] = lambda: Actor(username, "curator")


def _ensure_hgnc_namespace(client):
    _curator("namespace-seed-curator")
    response = client.post("/biological-identifiers/namespaces", json={
        "prefix": "hgnc", "namespace_name": "HGNC gene identifiers",
        "description": "Synthetic test namespace profile; no external lookup is performed.",
        "accession_pattern": "^[0-9]+$", "allowed_node_types": ["gene"],
        "registry_status": "provisional", "taxon_scope_id": "9606",
        "source_reference": "https://example.org/synthetic-namespace-profile",
    })
    assert response.status_code == 201, response.text


def test_namespace_seed_and_shape_validation(client):
    _ensure_hgnc_namespace(client)
    namespaces = client.get("/biological-identifiers/namespaces").json()
    assert {item["prefix"] for item in namespaces} == {"hgnc"}
    assert namespaces[0]["registry_status"] == "provisional"

    response = client.post("/biological-identifiers/validate", json={
        "validation_id": "VALIDATION-UNKNOWN-NS",
        "identifier": "unknown:ABC-123",
    })
    assert response.status_code == 201, response.text
    assert response.json()["validation_status"] == "unknown_namespace"
    assert response.json()["details"]["external_lookup_performed"] is False


def test_curated_cross_reference_validation_and_taxon_compatibility(client):
    _node(client)
    _ensure_hgnc_namespace(client)
    _curator()
    taxon = client.post("/biological-identifiers/taxa", json={
        "taxon_id": "9606", "scientific_name": "Homo sapiens", "rank": "species",
        "source_release": "synthetic-taxonomy-1", "source_reference": "https://example.org/synthetic-taxonomy",
    })
    assert taxon.status_code == 201, taxon.text

    assertion = client.post("/biological-identifiers/nodes/IDENTITY-GENE-001/identifiers", json={
        "identifier_id": "IDENTIFIER-HGNC-001", "namespace_prefix": "HGNC",
        "accession": "1234", "source_reference": "https://example.org/synthetic-cross-reference",
        "source_release": "fixture-1", "assertion_basis": "curator_reviewed",
    })
    assert assertion.status_code == 201, assertion.text
    assert assertion.json()["canonical_curie"] == "hgnc:1234"

    matched = client.post("/biological-identifiers/validate", json={
        "validation_id": "VALIDATION-MATCH-001", "identifier": "HGNC:1234",
        "requested_node_type": "gene", "requested_taxon_id": "9606",
    })
    assert matched.status_code == 201, matched.text
    assert matched.json()["validation_status"] == "matched"
    assert matched.json()["candidate_node_ids"] == ["IDENTITY-GENE-001"]
    assert matched.json()["details"]["external_lookup_performed"] is False

    wrong_taxon = client.post("/biological-identifiers/validate", json={
        "validation_id": "VALIDATION-TAXON-001", "identifier": "hgnc:1234",
        "requested_node_type": "gene", "requested_taxon_id": "10090",
    })
    assert wrong_taxon.status_code == 201, wrong_taxon.text
    assert wrong_taxon.json()["validation_status"] == "incompatible_taxon"

    wrong_type = client.post("/biological-identifiers/validate", json={
        "validation_id": "VALIDATION-TYPE-001", "identifier": "hgnc:1234",
        "requested_node_type": "protein",
    })
    assert wrong_type.status_code == 201, wrong_type.text
    assert wrong_type.json()["validation_status"] == "incompatible_node_type"


def test_identifier_uniqueness_and_invalid_accession(client):
    _node(client, "IDENTITY-GENE-A")
    _node(client, "IDENTITY-GENE-B")
    _ensure_hgnc_namespace(client)
    _curator("identity-curator-unique")

    first = client.post("/biological-identifiers/nodes/IDENTITY-GENE-A/identifiers", json={
        "identifier_id": "IDENTIFIER-UNIQUE-A", "namespace_prefix": "hgnc",
        "accession": "54321", "source_reference": "https://example.org/source-a",
    })
    assert first.status_code == 201, first.text
    duplicate = client.post("/biological-identifiers/nodes/IDENTITY-GENE-B/identifiers", json={
        "identifier_id": "IDENTIFIER-UNIQUE-B", "namespace_prefix": "hgnc",
        "accession": "54321", "source_reference": "https://example.org/source-b",
    })
    assert duplicate.status_code == 409

    invalid = client.post("/biological-identifiers/validate", json={
        "validation_id": "VALIDATION-INVALID-ACCESSION", "identifier": "hgnc:NOT-HGNC",
    })
    assert invalid.status_code == 201
    assert invalid.json()["validation_status"] == "invalid_accession"


def test_synonym_requires_independent_review_and_does_not_merge_nodes(client):
    _node(client, "IDENTITY-SYN-NODE")
    proposal = client.post("/biological-identifiers/nodes/IDENTITY-SYN-NODE/synonyms", json={
        "synonym_id": "SYNONYM-PROPOSAL-001", "synonym": "Synthetic alias alpha",
        "synonym_type": "exact", "language_code": "en",
        "source_reference": "https://example.org/synthetic-synonym-source",
    })
    assert proposal.status_code == 201, proposal.text
    assert proposal.json()["review_status"] == "pending"

    self_review = client.post("/biological-identifiers/synonyms/SYNONYM-PROPOSAL-001/reviews", json={
        "review_id": "SYNONYM-SELF-REVIEW", "decision": "accept",
        "rationale": "Not an independent review.",
    })
    assert self_review.status_code == 403

    _curator("independent-synonym-curator")
    accepted = client.post("/biological-identifiers/synonyms/SYNONYM-PROPOSAL-001/reviews", json={
        "review_id": "SYNONYM-REVIEW-001", "decision": "accept",
        "rationale": "Accepted for synthetic software test only.",
    })
    assert accepted.status_code == 201, accepted.text
    synonyms = client.get("/biological-identifiers/nodes/IDENTITY-SYN-NODE/synonyms").json()
    assert synonyms[0]["review_status"] == "accept"
    assert synonyms[0]["identity_effect"].startswith("none")


def test_namespace_profile_cannot_be_self_promoted(client):
    _curator("namespace-curator")
    response = client.post("/biological-identifiers/namespaces", json={
        "prefix": "synthetic", "namespace_name": "Synthetic test namespace",
        "accession_pattern": "^[A-Z]+-[0-9]+$", "allowed_node_types": ["gene"],
        "registry_status": "active", "source_reference": "https://example.org/namespace",
    })
    assert response.status_code == 422

    provisional = client.post("/biological-identifiers/namespaces", json={
        "prefix": "opaque", "namespace_name": "Opaque local identity", "accession_pattern": "^[A-Z0-9]+$",
        "allowed_node_types": [], "registry_status": "provisional",
        "source_reference": "https://example.org/opaque-namespace",
    })
    assert provisional.status_code == 201, provisional.text
    validation = client.post("/biological-identifiers/validate", json={
        "validation_id": "VALIDATION-OPAQUE", "identifier": "opaque:ABC123",
    })
    assert validation.status_code == 201
    assert validation.json()["validation_status"] == "incompatible_node_type"


def test_hgnc_taxon_scope_blocks_nonhuman_node(client):
    _node(client, "IDENTITY-MOUSE-GENE", taxon_id="10090")
    _ensure_hgnc_namespace(client)
    _curator("identity-curator-taxon-scope")
    response = client.post("/biological-identifiers/nodes/IDENTITY-MOUSE-GENE/identifiers", json={
        "identifier_id": "IDENTIFIER-HGNC-MOUSE", "namespace_prefix": "hgnc",
        "accession": "9876", "source_reference": "https://example.org/synthetic-hgnc-crossref",
    })
    assert response.status_code == 422

    validation = client.post("/biological-identifiers/validate", json={
        "validation_id": "VALIDATION-HGNC-MOUSE", "identifier": "hgnc:9876",
        "requested_node_type": "gene", "requested_taxon_id": "10090",
    })
    assert validation.status_code == 201
    assert validation.json()["validation_status"] == "incompatible_taxon"


def test_legacy_identifier_conflict_is_detected_before_assertion(client):
    _node(client, "IDENTITY-LEGACY-OWNER", identifiers=[{"namespace": "hgnc", "value": "7777"}])
    _node(client, "IDENTITY-LEGACY-OTHER")
    _ensure_hgnc_namespace(client)
    _curator("identity-curator-legacy")
    response = client.post("/biological-identifiers/nodes/IDENTITY-LEGACY-OTHER/identifiers", json={
        "identifier_id": "IDENTIFIER-LEGACY-CONFLICT", "namespace_prefix": "hgnc",
        "accession": "7777", "source_reference": "https://example.org/synthetic-source",
    })
    assert response.status_code == 409
