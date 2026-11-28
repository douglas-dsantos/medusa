def _model_payload(model_id="MECH-CHAIN-001"):
    return {
        "model_id": model_id,
        "name": "Synthetic three-compartment chain",
        "version": "0.1.0",
        "purpose": "Exercise a mathematical ODE scaffold using invented states only",
        "states": [
            {"name": "A", "unit": "a.u.", "description": "Synthetic compartment A"},
            {"name": "B", "unit": "a.u.", "description": "Synthetic compartment B"},
            {"name": "C", "unit": "a.u.", "description": "Synthetic compartment C"},
        ],
        "parameters": [
            {"name": "k1", "unit": "1/time", "default_value": 0.5, "lower_bound": 0.0, "upper_bound": 2.0},
            {"name": "k2", "unit": "1/time", "default_value": 0.2, "lower_bound": 0.0, "upper_bound": 2.0},
        ],
        "reactions": [
            {"reaction_id": "A_to_B", "rate_parameter": "k1", "reactants": {"A": 1}, "stoichiometry": {"A": -1, "B": 1}},
            {"reaction_id": "B_to_C", "rate_parameter": "k2", "reactants": {"B": 1}, "stoichiometry": {"B": -1, "C": 1}},
        ],
        "linked_mechanism_codes": ["AGE-07"],
        "reference_notes": "Synthetic software fixture; no biological mapping is asserted.",
    }


def test_mechanistic_model_registration_simulation_and_readback(synthetic_setup):
    created = synthetic_setup.post("/mechanistic-models", json=_model_payload())
    assert created.status_code == 201, created.text
    model = created.json()
    assert model["engine_version"] == "0.2.0"
    assert model["linked_mechanism_codes"] == ["AGE-07"]
    assert len(model["definition_digest"]) == 64

    run = synthetic_setup.post("/mechanistic-runs", json={
        "run_id": "MECH-RUN-CHAIN-001",
        "model_id": "MECH-CHAIN-001",
        "dataset_id": "DATASET-SYN-001",
        "initial_conditions": {"A": 1.0, "B": 0.0, "C": 0.0},
        "parameter_values": {"k1": 0.45},
        "timepoints": [0, 1, 2, 3, 4, 5, 6],
    })
    assert run.status_code == 201, run.text
    report = run.json()
    assert report["result"]["synthetic_only"] is True
    assert report["result"]["trajectory"][-1]["C"] > 0
    assert report["result"]["sensitivity_matrix_screen"]["practical_identifiability_assessed"] is False
    assert len(report["input_digest"]) == 64
    assert len(report["result_digest"]) == 64

    read = synthetic_setup.get("/mechanistic-runs/MECH-RUN-CHAIN-001")
    assert read.status_code == 200
    assert read.json()["result_digest"] == report["result_digest"]
    listed = synthetic_setup.get("/mechanistic-models")
    assert listed.status_code == 200
    assert listed.json()["total_returned"] == 1


def test_mechanistic_model_rejects_unsafe_or_invalid_definition(synthetic_setup):
    payload = _model_payload("MECH-INVALID-001")
    payload["reactions"][0]["rate_parameter"] = "not_declared"
    response = synthetic_setup.post("/mechanistic-models", json=payload)
    assert response.status_code == 422


def test_mechanistic_runs_require_approved_synthetic_dataset(client):
    created = client.post("/datasets", json={
        "dataset_id": "DATASET-NON-SYN-MECH", "name": "Non synthetic", "version": "1.0",
        "source_type": "public_authorized", "access_status": "approved",
        "authorization_reference": "SYNTHETIC-TEST-ONLY",
    })
    # The default application configuration blocks non-synthetic dataset registration.
    assert created.status_code == 403


def test_mechanistic_registration_rejects_unit_mismatch(synthetic_setup):
    payload = _model_payload("MECH-BAD-UNITS-001")
    payload["parameters"][0]["unit"] = "a.u."
    response = synthetic_setup.post("/mechanistic-models", json=payload)
    assert response.status_code == 422
    assert "unit validation failed" in response.text


def test_mechanistic_run_can_enable_global_sensitivity_and_uncertainty(synthetic_setup):
    created = synthetic_setup.post("/mechanistic-models", json=_model_payload("MECH-ENSEMBLE-001"))
    assert created.status_code == 201, created.text
    run = synthetic_setup.post("/mechanistic-runs", json={
        "run_id": "MECH-RUN-ENSEMBLE-001",
        "model_id": "MECH-ENSEMBLE-001",
        "dataset_id": "DATASET-SYN-001",
        "initial_conditions": {"A": 1.0, "B": 0.0, "C": 0.0},
        "parameter_values": {"k1": 0.45},
        "timepoints": [0, 1, 2, 3, 4, 5, 6],
        "global_sensitivity_trajectories": 5,
        "global_sensitivity_levels": 4,
        "global_sensitivity_seed": 42,
        "uncertainty_samples": 50,
        "uncertainty_seed": 43,
    })
    assert run.status_code == 201, run.text
    result = run.json()["result"]
    assert result["global_sensitivity"]["method"] == "Morris_elementary_effects"
    assert result["parameter_uncertainty"]["sample_count"] == 50
    assert result["unit_verification"]["unit_validation"] == "passed"
