from medusa.security import Actor, get_current_actor


def request_payload(benchmark_id="DEP-INF-API-001", **updates):
    configuration = {
        "number_of_studies": 8,
        "replications": 100,
        "effects_per_study": 2,
        "true_mean": 0.25,
        "true_tau_squared": 0.1,
        "true_within_cluster_correlation": 0.5,
        "working_within_cluster_correlation": 0.0,
        "working_tau_squared": 0.1,
        "seed": 20261107,
    }
    configuration.update(updates)
    return {"benchmark_id": benchmark_id, "configuration": configuration}


def test_dependence_inference_api_creates_immutable_benchmark_and_retrieves(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("dep-curator", "curator")
    created = client.post(
        "/biological-network/evidence-synthesis/dependence-inference-benchmarks",
        json=request_payload(),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["immutable"] is True
    assert body["synthetic_only"] is True
    assert body["clinical_use_authorized"] is False
    assert body["production_pooling_authorized"] is False
    assert body["result"]["cr0_independent_reference_cross_validation"]["status"] in {"passed", "partial"}
    assert body["result"]["cr2_external_package_validation"]["status"] == "not_executed"

    client.app.dependency_overrides[get_current_actor] = lambda: Actor("dep-viewer", "viewer")
    fetched = client.get(
        "/biological-network/evidence-synthesis/dependence-inference-benchmarks/DEP-INF-API-001"
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["benchmark_digest_valid"] is True
    assert fetched.json()["result"] == body["result"]


def test_dependence_inference_api_rejects_invalid_config(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("dep-curator", "curator")
    response = client.post(
        "/biological-network/evidence-synthesis/dependence-inference-benchmarks",
        json={"benchmark_id": "DEP-INF-BAD-01", "configuration": {"number_of_studies": 4}},
    )
    assert response.status_code == 422


def test_dependence_inference_api_rejects_duplicate_id(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("dep-curator", "curator")
    request = request_payload("DEP-INF-DUP-01", replications=100)
    first = client.post("/biological-network/evidence-synthesis/dependence-inference-benchmarks", json=request)
    second = client.post("/biological-network/evidence-synthesis/dependence-inference-benchmarks", json=request)
    assert first.status_code == 201, first.text
    assert second.status_code == 409, second.text


def test_dependence_inference_api_rejects_unknown_top_level_fields(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("dep-curator", "curator")
    request = request_payload("DEP-INF-EXTRA-01")
    request["patient_data"] = {"id": "not-allowed"}
    response = client.post("/biological-network/evidence-synthesis/dependence-inference-benchmarks", json=request)
    assert response.status_code == 422
