"""Tests for Marco 4 / Etapa 8 CellML 2.0 interoperability and FAIR mechanistic PROV-O."""

from __future__ import annotations

import pytest

from medusa.mechanistic.cellml import CELLML_NS, export_cellml, import_cellml

CHAIN_MODEL = {
    "time_unit": "time",
    "states": [
        {"name": "A", "unit": "a.u.", "description": ""},
        {"name": "B", "unit": "a.u.", "description": ""},
    ],
    "parameters": [
        {"name": "k1", "unit": "1/time", "default_value": 0.35, "lower_bound": 0.01, "upper_bound": 2.0},
    ],
    "reactions": [
        {
            "reaction_id": "A_to_B",
            "rate_parameter": "k1",
            "reactants": {"A": 1},
            "stoichiometry": {"A": -1, "B": 1},
        }
    ],
}


def test_cellml_round_trip_restricted_mass_action_and_second_order():
    xml = export_cellml("cellml_chain", "CellML Chain", CHAIN_MODEL)
    assert CELLML_NS in xml
    parsed = import_cellml(xml)
    assert parsed["model_id"] == "cellml_chain"
    assert parsed["reactions"][0]["reaction_id"] == "A_to_B"
    assert parsed["reactions"][0]["reactants"] == {"A": 1}
    assert parsed["reactions"][0]["stoichiometry"] == {"A": -1, "B": 1}

    dimer_model = {
        "time_unit": "s",
        "states": [
            {"name": "M", "unit": "a.u.", "description": ""},
            {"name": "D", "unit": "a.u.", "description": ""},
        ],
        "parameters": [
            {"name": "k_dim", "unit": "1/(a.u.*s)", "default_value": 0.15, "lower_bound": 0.01, "upper_bound": 5.0},
        ],
        "reactions": [
            {
                "reaction_id": "dimerize",
                "rate_parameter": "k_dim",
                "reactants": {"M": 2},
                "stoichiometry": {"M": -2, "D": 1},
            }
        ],
    }
    xml2 = export_cellml("dimer_model", "Dimer Model", dimer_model)
    parsed2 = import_cellml(xml2)
    assert parsed2["reactions"][0]["reactants"] == {"M": 2}
    assert parsed2["reactions"][0]["stoichiometry"] == {"M": -2, "D": 1}


@pytest.mark.parametrize(
    "xml",
    [
        "<not-cellml/>",
        "<!DOCTYPE x [<!ENTITY e SYSTEM 'file:///etc/passwd'>]><x>&e;</x>",
        f'<model xmlns="{CELLML_NS}" name="bad"><import href="https://evil.invalid/m.cellml"/></model>',
    ],
)
def test_cellml_rejects_invalid_root_dtd_or_external_import(xml):
    with pytest.raises(ValueError):
        import_cellml(xml)


def test_cellml_rejects_oversized_document():
    with pytest.raises(ValueError, match="exceeds 1 MB"):
        import_cellml(" " * 1_000_001)


def test_cellml_api_roundtrip_and_fair_mechanistic_prov(synthetic_setup):
    payload = {
        "model_id": "CELLML-RT-001",
        "name": "CellML Roundtrip Synthetic",
        "version": "1.0.0",
        "purpose": "Verify CellML 2.0 XML export, import, simulation, and FAIR PROV-O.",
        "states": CHAIN_MODEL["states"],
        "parameters": CHAIN_MODEL["parameters"],
        "reactions": CHAIN_MODEL["reactions"],
        "linked_mechanism_codes": ["AGE-05"],
    }
    created = synthetic_setup.post("/mechanistic-models", json=payload)
    assert created.status_code == 201, created.text

    exported = synthetic_setup.get("/mechanistic-models/CELLML-RT-001/cellml")
    assert exported.status_code == 200, exported.text
    assert "application/cellml+xml" in exported.headers["content-type"]

    imported = synthetic_setup.post(
        "/mechanistic-models/import-cellml",
        content=exported.text,
        headers={"Content-Type": "application/xml"},
    )
    assert imported.status_code == 201, imported.text
    imp_body = imported.json()
    assert imp_body["model_id"] == "CELLML-RT-001-CELLML-IMPORT"
    assert imp_body["definition"]["reactions"][0]["reaction_id"] == "A_to_B"

    sim = synthetic_setup.post(
        "/mechanistic-runs",
        json={
            "run_id": "MECH-RUN-CELLML-001",
            "model_id": imp_body["model_id"],
            "dataset_id": "DATASET-SYN-001",
            "initial_conditions": {"A": 1.0, "B": 0.0},
            "parameter_values": {"k1": 0.4},
            "timepoints": [0, 1, 2, 4, 6],
        },
    )
    assert sim.status_code == 201, sim.text

    prov_json = synthetic_setup.get("/fair/mechanistic-runs/MECH-RUN-CELLML-001/prov?format=jsonld")
    assert prov_json.status_code == 200, prov_json.text
    p_body = prov_json.json()
    assert p_body["run_id"] == "MECH-RUN-CELLML-001"
    assert p_body["clinical_use_authorized"] is False
    node_ids = {node["@id"] for node in p_body["jsonld"]["@graph"]}
    assert "urn:medusa:mechanistic-run:MECH-RUN-CELLML-001" in node_ids
    assert f"urn:medusa:mechanistic-model:{imp_body['model_id']}" in node_ids

    prov_ttl = synthetic_setup.get("/fair/mechanistic-runs/MECH-RUN-CELLML-001/prov?format=turtle")
    assert prov_ttl.status_code == 200
    assert "urn:medusa:mechanistic-run:MECH-RUN-CELLML-001" in prov_ttl.text

