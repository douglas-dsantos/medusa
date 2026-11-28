from medusa.security import Actor, get_current_actor


def request(benchmark_id="PROFILE-API-001", **configuration):
    config = {"profile_grid_points": 21, "joint_grid_points": 9}
    config.update(configuration)
    return {"benchmark_id": benchmark_id, "configuration": config}


def test_profile_likelihood_api_persists_and_retrieves_immutable_benchmark(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("profile-curator", "curator")
    response = client.post(
        "/biological-network/evidence-synthesis/profile-likelihood-benchmarks",
        json=request(),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["immutable"] is True
    assert body["synthetic_only"] is True
    assert body["clinical_use_authorized"] is False
    assert body["production_pooling_authorized"] is False
    assert body["result"]["external_validation"]["status"] == "not_executed"

    client.app.dependency_overrides[get_current_actor] = lambda: Actor("profile-viewer", "viewer")
    fetched = client.get(
        "/biological-network/evidence-synthesis/profile-likelihood-benchmarks/PROFILE-API-001"
    )
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["benchmark_digest_valid"] is True
    assert fetched.json()["result"] == body["result"]


def test_profile_likelihood_api_rejects_invalid_config_and_extra_fields(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("profile-curator", "curator")
    bad_config = client.post(
        "/biological-network/evidence-synthesis/profile-likelihood-benchmarks",
        json=request("PROFILE-BAD-01", confidence_level=80),
    )
    assert bad_config.status_code == 422
    bad_field = client.post(
        "/biological-network/evidence-synthesis/profile-likelihood-benchmarks",
        json={**request("PROFILE-BAD-02"), "patient_data": {"records": []}},
    )
    assert bad_field.status_code == 422


def test_profile_likelihood_api_requires_curator_or_admin(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("profile-researcher", "researcher")
    response = client.post(
        "/biological-network/evidence-synthesis/profile-likelihood-benchmarks",
        json=request("PROFILE-ROLE-01"),
    )
    assert response.status_code == 403


def test_profile_likelihood_api_can_persist_optional_v431_coverage_study(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("profile-curator-v431", "curator")
    payload = {
        "benchmark_id": "PROFILE-COVERAGE-V431",
        "configuration": {
            "profile_grid_points": 21,
            "joint_grid_points": 9,
            "coverage_study": {
                "study_counts": [3],
                "true_tau_squared_values": [0.0],
                "replications": 10,
                "bootstrap_replicates": 10,
                "confidence_levels": [90],
                "seed": 43102,
            },
        },
    }
    response = client.post("/biological-network/evidence-synthesis/profile-likelihood-benchmarks", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    coverage = body["result"]["interval_coverage_study"]
    assert coverage["schema"] == "medusa.synthetic-interval-coverage.v1"
    assert coverage["scenarios"][0]["scenario"]["rho_handling"] == "oracle_fixed_known"
    assert body["clinical_use_authorized"] is False
    fetched = client.get("/biological-network/evidence-synthesis/profile-likelihood-benchmarks/PROFILE-COVERAGE-V431")
    assert fetched.status_code == 200
    assert fetched.json()["benchmark_digest_valid"] is True


def test_profile_likelihood_api_persists_v432_joint_nuisance_bootstrap_confidence_sets(client):
    client.app.dependency_overrides[get_current_actor] = lambda: Actor("profile-curator-v432", "curator")
    payload = {
        "benchmark_id": "PROFILE-JOINT-BOOTSTRAP-V432",
        "configuration": {
            "profile_grid_points": 21,
            "joint_grid_points": 9,
            "coverage_study": {
                "rho_handling": "joint_estimated",
                "study_counts": [3],
                "true_tau_squared_values": [0.0],
                "candidate_tau_grid": [0.0],
                "replications": 10,
                "bootstrap_replicates": 10,
                "confidence_levels": [90],
                "seed": 43202,
            },
        },
    }
    response = client.post(
        "/biological-network/evidence-synthesis/profile-likelihood-benchmarks", json=payload
    )
    assert response.status_code == 201, response.text
    body = response.json()
    study = body["result"]["interval_coverage_study"]
    assert study["schema"] == "medusa.synthetic-joint-nuisance-bootstrap-intervals.v1"
    assert study["scenarios"][0]["scenario"]["rho_handling"] == "jointly_estimated_nuisance_parameter"
    assert study["scenarios"][0]["grid_approximated_confidence_sets"]
    assert body["clinical_use_authorized"] is False
    fetched = client.get(
        "/biological-network/evidence-synthesis/profile-likelihood-benchmarks/PROFILE-JOINT-BOOTSTRAP-V432"
    )
    assert fetched.status_code == 200
    assert fetched.json()["benchmark_digest_valid"] is True
