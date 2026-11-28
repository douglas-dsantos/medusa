from __future__ import annotations

from medusa.external.adapters import AdapterResult, validate_query
import medusa.api.main as api_main


def _result(data, release="2026_01"):
    return AdapterResult(
        source_catalog="uniprot", query_type="accession", query_value="P12345",
        requested_uri="https://rest.uniprot.org/uniprotkb/P12345.json",
        fetch_status="success", http_status=200, source_release=release,
        source_release_date="2026-01-01", response_count=1, response_json=data,
    )


def test_source_catalog_lists_only_allowlisted_services(client):
    response = client.get("/external-references/sources")
    assert response.status_code == 200
    assert {item["source_catalog"] for item in response.json()} == {"hgnc", "uniprot", "reactome"}
    assert all(item["automatic_promotion"] is False for item in response.json())


def test_query_validation_blocks_unsupported_or_injected_values():
    assert validate_query("hgnc", "hgnc_id", "HGNC:1097") == "1097"
    assert validate_query("reactome", "stable_id", "R-HSA-123456") == "R-HSA-123456"
    try:
        validate_query("uniprot", "accession", "P12345/../../other")
        assert False, "Expected invalid accession"
    except ValueError:
        pass
    try:
        validate_query("hgnc", "symbol", "TP53&x=y")
        assert False, "Expected invalid symbol"
    except ValueError:
        pass


def test_external_lookup_persists_immutable_snapshot_and_digest(client, monkeypatch):
    calls = []
    def fake_fetch(source, query_type, query_value):
        calls.append((source, query_type, query_value))
        return _result({"primaryAccession": "P12345", "proteinDescription": {"recommendedName": "Example"}})
    monkeypatch.setattr(api_main, "fetch_external_record", fake_fetch)

    response = client.post("/external-references/lookups", json={
        "source_catalog": "uniprot", "query_type": "accession", "query_value": "P12345"
    })
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["fetch_status"] == "success"
    assert len(data["response_digest"]) == 64
    assert data["source_release"] == "2026_01"
    assert data["curation_effect"].startswith("none;")
    assert calls == [("uniprot", "accession", "P12345")]


def test_external_lookup_uses_one_hour_cache_unless_force_refresh(client, monkeypatch):
    calls = []
    def fake_fetch(source, query_type, query_value):
        calls.append(query_value)
        return _result({"primaryAccession": "P12345", "version": len(calls)})
    monkeypatch.setattr(api_main, "fetch_external_record", fake_fetch)
    payload = {"source_catalog": "uniprot", "query_type": "accession", "query_value": "P12345"}
    first = client.post("/external-references/lookups", json=payload)
    cached = client.post("/external-references/lookups", json=payload)
    forced = client.post("/external-references/lookups", json={**payload, "force_refresh": True})
    assert first.status_code == 201
    assert cached.status_code == 200
    assert cached.json()["cache_hit"] is True
    assert forced.status_code == 201
    assert calls == ["P12345", "P12345"]


def test_bad_external_query_is_rejected_before_network(client, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("network must not be called")
    monkeypatch.setattr(api_main, "fetch_external_record", fail)
    response = client.post("/external-references/lookups", json={
        "source_catalog": "uniprot", "query_type": "accession", "query_value": "P12345/evil"
    })
    assert response.status_code == 422


def test_compare_snapshots_identifies_changed_json_fields(client, monkeypatch):
    records = [
        {"primaryAccession": "P12345", "proteinDescription": {"name": "Old"}},
        {"primaryAccession": "P12345", "proteinDescription": {"name": "New"}},
    ]
    def fake_fetch(source, query_type, query_value):
        return _result(records.pop(0))
    monkeypatch.setattr(api_main, "fetch_external_record", fake_fetch)
    payload = {"source_catalog": "uniprot", "query_type": "accession", "query_value": "P12345", "force_refresh": True}
    assert client.post("/external-references/lookups", json=payload).status_code == 201
    assert client.post("/external-references/lookups", json=payload).status_code == 201
    response = client.get("/external-references/changes/uniprot/accession/P12345")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "changed"
    assert "proteinDescription.name" in data["changed_fields"]
    assert "biological significance" in data["change_detection"]


def test_not_found_result_is_stored_but_not_cached(client, monkeypatch):
    calls = []
    def fake_fetch(source, query_type, query_value):
        calls.append(query_value)
        return AdapterResult(
            source_catalog="hgnc", query_type="symbol", query_value=query_value,
            requested_uri="https://rest.genenames.org/fetch/symbol/NOTREAL",
            fetch_status="not_found", http_status=200, source_release="unreported",
            source_release_date=None, response_count=0, response_json={"response": {"numFound": 0, "docs": []}},
        )
    monkeypatch.setattr(api_main, "fetch_external_record", fake_fetch)
    payload = {"source_catalog": "hgnc", "query_type": "symbol", "query_value": "NOTREAL"}
    one = client.post("/external-references/lookups", json=payload)
    two = client.post("/external-references/lookups", json=payload)
    assert one.json()["fetch_status"] == "not_found"
    assert two.json()["cache_hit"] is False
    assert calls == ["NOTREAL", "NOTREAL"]


def test_lookup_history_can_be_filtered(client, monkeypatch):
    def fake_fetch(source, query_type, query_value):
        from dataclasses import replace
        return replace(_result({"primaryAccession": query_value}), query_value=query_value)
    monkeypatch.setattr(api_main, "fetch_external_record", fake_fetch)
    for value in ("P12345", "Q9Y261"):
        assert client.post("/external-references/lookups", json={
            "source_catalog": "uniprot", "query_type": "accession", "query_value": value,
            "force_refresh": True,
        }).status_code == 201
    response = client.get("/external-references/lookups?source_catalog=uniprot&query_value=P12345")
    assert response.status_code == 200
    assert [item["query_value"] for item in response.json()] == ["P12345"]


def test_hgnc_adapter_extracts_source_last_modified_from_info(monkeypatch):
    import json
    import medusa.external.adapters as adapters
    payloads = [
        (200, {}, json.dumps({"response": {"numFound": 1, "docs": [{"hgnc_id": "HGNC:11998", "symbol": "TP53"}]}}).encode()),
        (200, {}, json.dumps({"lastModified": "2026-11-01"}).encode()),
    ]
    monkeypatch.setattr(adapters, "_http_get", lambda *args, **kwargs: payloads.pop(0))
    result = adapters.fetch_external_record("hgnc", "symbol", "TP53")
    assert result.fetch_status == "success"
    assert result.response_count == 1
    assert result.source_release == "2026-11-01"
    assert result.response_json["response"]["docs"][0]["symbol"] == "TP53"


def test_uniprot_adapter_preserves_rate_limit_retry_after(monkeypatch):
    import medusa.external.adapters as adapters
    monkeypatch.setattr(adapters, "_http_get", lambda *args, **kwargs: (429, {"retry-after": "30"}, b'{"error":"rate limited"}'))
    result = adapters.fetch_external_record("uniprot", "accession", "P05067")
    assert result.fetch_status == "rate_limited"
    assert result.http_status == 429
    assert result.retry_after == "30"
    assert result.response_json is None


def test_reactome_adapter_captures_database_release(monkeypatch):
    import json
    import medusa.external.adapters as adapters
    responses = [
        (200, {}, json.dumps({"stId": "R-HSA-141409", "displayName": "Example event"}).encode()),
        (200, {}, b"100\n"),
    ]
    monkeypatch.setattr(adapters, "_http_get", lambda *args, **kwargs: responses.pop(0))
    result = adapters.fetch_external_record("reactome", "stable_id", "R-HSA-141409")
    assert result.fetch_status == "success"
    assert result.source_release == "100"
    assert result.response_json["stId"] == "R-HSA-141409"
