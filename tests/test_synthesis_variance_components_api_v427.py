from medusa.security import Actor, get_current_actor


def request(benchmark_id="VARCOMP-API-001", **updates):
    config = {
        "number_of_studies": 10,
        "replications": 100,
        "effects_per_study": 2,
        "cluster_size_design": "balanced",
        "true_tau_squared": 0.15,
        "true_sampling_error_correlation": 0.35,
        "within_study_se_design": "balanced",
        "within_study_se": 0.45,
        "seed": 20261107,
    }
    config.update(updates)
    return {"benchmark_id": benchmark_id, "configuration": config}


def test_variance_component_api_persists_and_retrieves_immutable_benchmark(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("variance-curator", "curator")
    response = client.post(
        "/biological-network/evidence-synthesis/variance-component-benchmarks",
        json=request(),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["immutable"] is True
    assert body["synthetic_only"] is True
    assert body["clinical_use_authorized"] is False
    assert body["production_pooling_authorized"] is False
    assert body["result"]["dense_reml_reference_crosscheck"]["status"] == "passed"
    assert body["result"]["metafor_estimation_fixture"]["status"] == "passed"
    assert body["result"]["metafor_external_validation"]["status"] == "not_executed"

    client.app.dependency_overrides[get_current_actor] = lambda: Actor("variance-viewer", "viewer")
    fetched = client.get(
        "/biological-network/evidence-synthesis/variance-component-benchmarks/VARCOMP-API-001"
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["benchmark_digest_valid"] is True
    assert fetched.json()["result"] == body["result"]


def test_variance_component_api_rejects_invalid_configuration(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("variance-curator", "curator")
    response = client.post(
        "/biological-network/evidence-synthesis/variance-component-benchmarks",
        json=request("VARCOMP-BAD-01", true_sampling_error_correlation=1.0),
    )
    assert response.status_code == 422


def test_variance_component_api_rejects_duplicate_id(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("variance-curator", "curator")
    payload = request("VARCOMP-DUP-01")
    first = client.post("/biological-network/evidence-synthesis/variance-component-benchmarks", json=payload)
    second = client.post("/biological-network/evidence-synthesis/variance-component-benchmarks", json=payload)
    assert first.status_code == 201, first.text
    assert second.status_code == 409, second.text


def test_variance_component_api_rejects_unexpected_clinical_fields(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("variance-curator", "curator")
    payload = request("VARCOMP-EXTRA-01")
    payload["patient_data"] = {"records": []}
    response = client.post("/biological-network/evidence-synthesis/variance-component-benchmarks", json=payload)
    assert response.status_code == 422


def test_variance_component_api_requires_curator_or_admin(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("variance-researcher", "researcher")
    response = client.post(
        "/biological-network/evidence-synthesis/variance-component-benchmarks",
        json=request("VARCOMP-ROLE-01"),
    )
    assert response.status_code == 403
