from __future__ import annotations

from medusa.external.adapters import AdapterResult
import medusa.api.main as api_main


def _mock_result(source, query_type, query_value, data, uri, release="fixture-release-1"):
    return AdapterResult(
        source_catalog=source,
        query_type=query_type,
        query_value=query_value,
        requested_uri=uri,
        fetch_status="success",
        http_status=200,
        source_release=release,
        source_release_date="2026-10-01",
        response_count=1,
        response_json=data,
    )


def _lookup(client, monkeypatch, source, query_type, query_value, data, uri):
    monkeypatch.setattr(
        api_main,
        "fetch_external_record",
        lambda s, t, v: _mock_result(s, t, v, data, uri),
    )
    response = client.post("/external-references/lookups", json={
        "source_catalog": source,
        "query_type": query_type,
        "query_value": query_value,
        "force_refresh": True,
    })
    assert response.status_code == 201, response.text
    return response.json()


def _bridge(client, fetch_id, bridge_id="BRIDGE-001", import_id="IMPORT-EXT-001"):
    return client.post("/external-references/staging-bridges", json={
        "bridge_id": bridge_id,
        "fetch_id": fetch_id,
        "import_id": import_id,
        "notes": "Synthetic software fixture only.",
    })


def test_hgnc_snapshot_bridges_to_quarantined_gene_candidate_without_registry_mutation(client, monkeypatch):
    snapshot = _lookup(
        client, monkeypatch, "hgnc", "symbol", "TP53",
        {"response": {"numFound": 1, "docs": [{
            "hgnc_id": "HGNC:11998", "symbol": "TP53", "name": "tumor protein p53",
            "alias_symbol": ["P53"], "prev_symbol": ["BCC7"],
        }]}},
        "https://rest.genenames.org/fetch/symbol/TP53",
    )
    response = _bridge(client, snapshot["fetch_id"])
    assert response.status_code == 201, response.text
    bridge = response.json()
    assert bridge["source_catalog"] == "hgnc"
    assert bridge["record_count"] == 1
    assert bridge["source_response_digest"] == snapshot["response_digest"]
    assert bridge["automatic_promotion"] is False
    assert bridge["transformation_report"]["canonical_registry_mutated"] is False
    assert client.get("/external-references/staging-bridges/BRIDGE-001").status_code == 200
    assert any(x["bridge_id"] == "BRIDGE-001" for x in client.get("/external-references/staging-bridges").json())

    records = client.get("/external-references/staging-bridges/BRIDGE-001/records").json()
    candidate = records["records"][0]
    assert candidate["source_identifier"] == "11998"
    assert candidate["curie"] == "hgnc:11998"
    assert candidate["node_type"] == "gene"
    assert candidate["taxon_id"] == "9606"
    assert candidate["synonyms"] == ["P53", "BCC7"]
    assert records["canonical_registry_mutated"] is False

    # Canonical registry remains untouched; suggestions are only read-only local hints.
    assert client.get("/biological-network/nodes").json() == []
    suggestions = client.get(bridge["mapping_suggestions_endpoint"]).json()
    assert suggestions["suggestions"][0]["status"] == "unmatched"
    assert client.get("/biological-network/nodes").json() == []


def test_uniprot_snapshot_bridges_protein_and_taxonomy_metadata(client, monkeypatch):
    snapshot = _lookup(
        client, monkeypatch, "uniprot", "accession", "P05067",
        {
            "primaryAccession": "P05067",
            "uniProtkbId": "A4_HUMAN",
            "proteinDescription": {"recommendedName": {"fullName": {"value": "Amyloid-beta precursor protein"}}},
            "genes": [{"geneName": {"value": "APP"}}],
            "organism": {"scientificName": "Homo sapiens", "taxonId": 9606},
        },
        "https://rest.uniprot.org/uniprotkb/P05067.json",
    )
    response = _bridge(client, snapshot["fetch_id"], "BRIDGE-UNIPROT", "IMPORT-UNIPROT")
    assert response.status_code == 201, response.text
    candidate = client.get("/external-references/staging-bridges/BRIDGE-UNIPROT/records").json()["records"][0]
    assert candidate["source_identifier"] == "P05067"
    assert candidate["node_type"] == "protein"
    assert candidate["label"] == "Amyloid-beta precursor protein"
    assert candidate["synonyms"] == ["APP"]
    assert candidate["organism_code"] == "human"
    assert candidate["taxon_id"] == "9606"


def test_reactome_pathway_snapshot_bridges_as_process_candidate(client, monkeypatch):
    snapshot = _lookup(
        client, monkeypatch, "reactome", "stable_id", "R-HSA-123456",
        {
            "stId": "R-HSA-123456", "displayName": "Synthetic pathway fixture",
            "schemaClass": "Pathway", "speciesName": "Homo sapiens",
            "species": {"taxId": 9606},
        },
        "https://reactome.org/ContentService/data/query/R-HSA-123456",
    )
    response = _bridge(client, snapshot["fetch_id"], "BRIDGE-REACTOME", "IMPORT-REACTOME")
    assert response.status_code == 201, response.text
    candidate = client.get("/external-references/staging-bridges/BRIDGE-REACTOME/records").json()["records"][0]
    assert candidate["curie"] == "reactome:R-HSA-123456"
    assert candidate["node_type"] == "process"
    assert candidate["taxon_id"] == "9606"


def test_bridge_rejects_non_successful_snapshot_and_duplicate_fetch(client, monkeypatch):
    from medusa.external.adapters import AdapterResult
    monkeypatch.setattr(api_main, "fetch_external_record", lambda *_: AdapterResult(
        source_catalog="hgnc", query_type="symbol", query_value="NOPE",
        requested_uri="https://rest.genenames.org/fetch/symbol/NOPE",
        fetch_status="not_found", http_status=200, source_release="unreported",
        source_release_date=None, response_count=0,
        response_json={"response": {"numFound": 0, "docs": []}},
    ))
    lookup = client.post("/external-references/lookups", json={
        "source_catalog": "hgnc", "query_type": "symbol", "query_value": "NOPE", "force_refresh": True,
    })
    assert lookup.status_code == 201
    blocked = _bridge(client, lookup.json()["fetch_id"])
    assert blocked.status_code == 422

    successful = _lookup(
        client, monkeypatch, "hgnc", "symbol", "TP53",
        {"response": {"numFound": 1, "docs": [{"hgnc_id": "HGNC:11998", "symbol": "TP53", "name": "tumor protein p53"}]}},
        "https://rest.genenames.org/fetch/symbol/TP53",
    )
    first = _bridge(client, successful["fetch_id"], "BRIDGE-DUP-1", "IMPORT-DUP-1")
    second = _bridge(client, successful["fetch_id"], "BRIDGE-DUP-2", "IMPORT-DUP-2")
    assert first.status_code == 201
    assert second.status_code == 409


def test_reactome_unsupported_class_is_not_staged(client, monkeypatch):
    snapshot = _lookup(
        client, monkeypatch, "reactome", "stable_id", "R-HSA-123456",
        {"stId": "R-HSA-123456", "displayName": "A protein", "schemaClass": "PhysicalEntity"},
        "https://reactome.org/ContentService/data/query/R-HSA-123456",
    )
    response = _bridge(client, snapshot["fetch_id"], "BRIDGE-UNSUPPORTED", "IMPORT-UNSUPPORTED")
    assert response.status_code == 422
    assert client.get("/biological-network/imports").json() == []


def test_bridge_mapping_suggestions_use_source_namespace_as_nonbinding_hint(client, monkeypatch):
    snapshot = _lookup(
        client, monkeypatch, "hgnc", "symbol", "TP53",
        {"response": {"numFound": 1, "docs": [{"hgnc_id": "HGNC:11998", "symbol": "TP53", "name": "tumor protein p53"}]}},
        "https://rest.genenames.org/fetch/symbol/TP53",
    )
    bridge = _bridge(client, snapshot["fetch_id"], "BRIDGE-IDENTITY-HINT", "IMPORT-IDENTITY-HINT").json()
    node = client.post("/biological-network/nodes", json={
        "node_id": "NODE-TP53-LOCAL", "label": "TP53", "node_type": "gene",
        "organism_code": "human", "taxon_id": "9606",
        "identifiers": [{"namespace": "hgnc", "value": "11998"}],
        "description": "Local curated registry fixture.",
    })
    assert node.status_code == 201, node.text
    suggestions = client.get(bridge["mapping_suggestions_endpoint"]).json()
    assert suggestions["suggestions"][0]["status"] == "exact_identifier"
    assert suggestions["suggestions"][0]["candidates"] == ["NODE-TP53-LOCAL"]
    # Candidate generation is informational; no mapping or merge was recorded.
    assert client.get(f"/biological-network/imports/{bridge['import_id']}/mappings").json() == []
    assert client.get("/biological-network/nodes/NODE-TP53-LOCAL").status_code == 200


def test_external_hgnc_candidate_can_follow_existing_independent_curation_and_keep_real_source_lineage(client, monkeypatch):
    from medusa.security import Actor, get_current_actor

    snapshot = _lookup(
        client, monkeypatch, "hgnc", "symbol", "TP53",
        {"response": {"numFound": 1, "docs": [{"hgnc_id": "HGNC:11998", "symbol": "TP53", "name": "tumor protein p53"}]}},
        "https://rest.genenames.org/fetch/symbol/TP53",
    )
    bridged = _bridge(client, snapshot["fetch_id"], "BRIDGE-CURATION", "IMPORT-CURATION")
    assert bridged.status_code == 201, bridged.text

    proposed = client.post("/biological-network/imports/IMPORT-CURATION/mappings", json={
        "mapping_id": "MAP-HGNC-TP53", "record_index": 0,
        "source_identifier": "11998", "canonical_entity_type": "node",
        "mapping_status": "new", "mapping_strategy": "cross_reference",
        "proposed_payload": {
            "node_id": "NODE-HGNC-TP53", "label": "TP53", "node_type": "gene",
            "organism_code": "human", "taxon_id": "9606",
            "identifiers": [{"namespace": "hgnc", "value": "11998"}],
            "description": "Candidate created only in a synthetic software test.",
        },
    })
    assert proposed.status_code == 201, proposed.text

    api_main.app.dependency_overrides[get_current_actor] = lambda: Actor("independent-curator", "curator")
    terms = client.post("/biological-network/imports/IMPORT-CURATION/license-reviews", json={
        "review_id": "TERMS-HGNC-TEST", "decision": "approved_for_ingestion",
        "license_name": "Synthetic test fixture terms", "license_reference": "https://example.org/synthetic-fixture-terms",
        "terms_checked": True, "ingestion_permitted": True,
        "redistribution_allowed": False, "derivative_allowed": False,
        "attribution_required": False, "attribution_text": "",
        "notes": "Synthetic software test only; not a real HGNC license assessment.",
    })
    assert terms.status_code == 201, terms.text

    review = client.post("/biological-network/import-mappings/MAP-HGNC-TP53/reviews", json={
        "review_id": "REVIEW-HGNC-TP53", "decision": "approve",
        "rationale": "Synthetic fixture review for end-to-end testing.",
    })
    assert review.status_code == 201, review.text

    promoted = client.post("/biological-network/imports/IMPORT-CURATION/promote", json={
        "promotion_id": "PROMOTION-HGNC-TEST", "mapping_ids": ["MAP-HGNC-TP53"],
    })
    assert promoted.status_code == 201, promoted.text
    assert promoted.json()["promoted_count"] == 1

    lineage = client.get("/biological-network/provenance/node/NODE-HGNC-TP53").json()
    assert lineage["lineage_count"] == 1
    assert lineage["lineage"][0]["source_catalog"] == "hgnc"
    assert lineage["lineage"][0]["source_release"] == "fixture-release-1"
    assert lineage["lineage"][0]["source_identifier"] == "11998"
