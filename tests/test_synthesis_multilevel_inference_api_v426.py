from medusa.security import Actor, get_current_actor


def payload(benchmark_id="MULTILEVEL-API-001", **updates):
    configuration = {
        "number_of_studies": 10,
        "replications": 100,
        "effects_per_study": 2,
        "true_intercept": 0.0,
        "true_moderator_effect": 0.4,
        "true_tau_squared": 0.15,
        "working_tau_squared": 0.15,
        "true_within_cluster_correlation": 0.4,
        "working_within_cluster_correlation": 0.1,
        "seed": 20261107,
    }
    configuration.update(updates)
    return {"benchmark_id": benchmark_id, "configuration": configuration}


def test_multilevel_api_persists_immutable_benchmark_and_retrieves(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("multilevel-curator", "curator")
    created = client.post(
        "/biological-network/evidence-synthesis/multilevel-inference-benchmarks",
        json=payload(),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["immutable"] is True
    assert body["synthetic_only"] is True
    assert body["clinical_use_authorized"] is False
    assert body["production_pooling_authorized"] is False
    assert body["result"]["cr2_matrix_reference_crosscheck"]["status"] == "passed"
    assert body["result"]["clubSandwich_external_validation"]["status"] == "not_executed"

    client.app.dependency_overrides[get_current_actor] = lambda: Actor("multilevel-viewer", "viewer")
    fetched = client.get(
        "/biological-network/evidence-synthesis/multilevel-inference-benchmarks/MULTILEVEL-API-001"
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["benchmark_digest_valid"] is True
    assert fetched.json()["result"] == body["result"]


def test_multilevel_api_rejects_invalid_configuration(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("multilevel-curator", "curator")
    response = client.post(
        "/biological-network/evidence-synthesis/multilevel-inference-benchmarks",
        json={"benchmark_id": "MULTILEVEL-BAD-01", "configuration": {"number_of_studies": 3}},
    )
    assert response.status_code == 422


def test_multilevel_api_rejects_duplicate_id(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("multilevel-curator", "curator")
    request = payload("MULTILEVEL-DUP-01")
    first = client.post("/biological-network/evidence-synthesis/multilevel-inference-benchmarks", json=request)
    second = client.post("/biological-network/evidence-synthesis/multilevel-inference-benchmarks", json=request)
    assert first.status_code == 201, first.text
    assert second.status_code == 409, second.text


def test_multilevel_api_rejects_clinical_data_field(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("multilevel-curator", "curator")
    request = payload("MULTILEVEL-EXTRA-01")
    request["patient_data"] = {"records": []}
    response = client.post("/biological-network/evidence-synthesis/multilevel-inference-benchmarks", json=request)
    assert response.status_code == 422


def test_multilevel_api_requires_curator_or_admin(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("multilevel-researcher", "researcher")
    response = client.post(
        "/biological-network/evidence-synthesis/multilevel-inference-benchmarks",
        json=payload("MULTILEVEL-ROLE-01"),
    )
    assert response.status_code == 403
