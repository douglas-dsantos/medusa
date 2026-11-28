from medusa.security import Actor, get_current_actor


def test_simulation_benchmark_api_persists_immutable_digest_and_retrieves(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("simulation-curator", "curator")
    created = client.post("/biological-network/evidence-synthesis/simulation-benchmarks", json={
        "benchmark_id": "SIM-BENCH-API-01",
        "configuration": {
            "number_of_studies": 5, "replications": 100, "true_mean": 0.2,
            "true_tau_squared": 0.15, "within_study_se_design": "balanced",
            "within_study_se": 0.45, "seed": 20261107,
        },
    })
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["benchmark_id"] == "SIM-BENCH-API-01"
    assert body["immutable"] is True
    assert body["synthetic_only"] is True
    assert body["clinical_use_authorized"] is False
    assert body["result"]["independent_reference_cross_validation"]["status"] == "passed"

    client.app.dependency_overrides[get_current_actor] = lambda: Actor("simulation-viewer", "viewer")
    fetched = client.get("/biological-network/evidence-synthesis/simulation-benchmarks/SIM-BENCH-API-01")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["benchmark_digest_valid"] is True
    assert fetched.json()["result"] == body["result"]


def test_simulation_benchmark_api_rejects_invalid_configuration(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("simulation-curator", "curator")
    response = client.post("/biological-network/evidence-synthesis/simulation-benchmarks", json={
        "benchmark_id": "SIM-BENCH-BAD-01",
        "configuration": {"number_of_studies": 2, "replications": 100},
    })
    assert response.status_code == 422


def test_simulation_benchmark_api_rejects_duplicate_id(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("simulation-curator", "curator")
    payload = {"benchmark_id": "SIM-BENCH-DUP-01", "configuration": {"replications": 100}}
    first = client.post("/biological-network/evidence-synthesis/simulation-benchmarks", json=payload)
    second = client.post("/biological-network/evidence-synthesis/simulation-benchmarks", json=payload)
    assert first.status_code == 201, first.text
    assert second.status_code == 409, second.text


def test_simulation_benchmark_api_rejects_unexpected_top_level_fields(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("simulation-curator", "curator")
    response = client.post("/biological-network/evidence-synthesis/simulation-benchmarks", json={
        "benchmark_id": "SIM-BENCH-EXTRA-01", "configuration": {"replications": 100},
        "clinical_data": {"records": []},
    })
    assert response.status_code == 422
