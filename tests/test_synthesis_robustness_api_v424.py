from medusa.security import Actor, get_current_actor


def payload(benchmark_id="ROBUST-BENCH-API-01", **configuration):
    config = {
        "number_of_studies": 5,
        "replications": 100,
        "true_mean": 0.25,
        "true_tau_squared": 0.1,
        "within_study_dependence": "shared_control_two_arm",
        "shared_control_correlation": 0.5,
        "effect_distribution": "student_t",
        "effect_t_df": 5,
        "sampling_distribution": "normal",
        "seed": 20261107,
    }
    config.update(configuration)
    return {"benchmark_id": benchmark_id, "configuration": config}


def test_robustness_benchmark_api_persists_immutable_digest_and_retrieves(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("robust-curator", "curator")
    created = client.post("/biological-network/evidence-synthesis/robustness-benchmarks", json=payload())
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["immutable"] is True
    assert body["synthetic_only"] is True
    assert body["clinical_use_authorized"] is False
    assert body["production_pooling_authorized"] is False
    assert body["result"]["gls_independent_reference_cross_validation"]["status"] in {"passed", "partial"}

    client.app.dependency_overrides[get_current_actor] = lambda: Actor("robust-viewer", "viewer")
    fetched = client.get("/biological-network/evidence-synthesis/robustness-benchmarks/ROBUST-BENCH-API-01")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["benchmark_digest_valid"] is True
    assert fetched.json()["result"] == body["result"]


def test_robustness_benchmark_api_rejects_invalid_configuration(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("robust-curator", "curator")
    response = client.post("/biological-network/evidence-synthesis/robustness-benchmarks", json={
        "benchmark_id": "ROBUST-BENCH-BAD-01",
        "configuration": {"number_of_studies": 2, "replications": 100},
    })
    assert response.status_code == 422


def test_robustness_benchmark_api_rejects_duplicate_id(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("robust-curator", "curator")
    request = payload("ROBUST-BENCH-DUP-01", replications=100)
    first = client.post("/biological-network/evidence-synthesis/robustness-benchmarks", json=request)
    second = client.post("/biological-network/evidence-synthesis/robustness-benchmarks", json=request)
    assert first.status_code == 201, first.text
    assert second.status_code == 409, second.text


def test_robustness_benchmark_api_rejects_unknown_top_level_fields(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("robust-curator", "curator")
    request = payload("ROBUST-BENCH-EXTRA-01")
    request["clinical_data"] = {"patient": "should-not-be-accepted"}
    response = client.post("/biological-network/evidence-synthesis/robustness-benchmarks", json=request)
    assert response.status_code == 422
