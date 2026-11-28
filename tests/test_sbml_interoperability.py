import pytest
from medusa.mechanistic.sbml import export_sbml, import_sbml

MODEL = {
    "states": [{"name": "A", "unit": "a.u.", "description": ""}, {"name": "B", "unit": "a.u.", "description": ""}],
    "parameters": [{"name": "k1", "unit": "1/time", "default_value": 0.2}],
    "reactions": [{"reaction_id": "A_to_B", "rate_parameter": "k1", "reactants": {"A": 1}, "stoichiometry": {"A": -1, "B": 1}}],
}

def test_sbml_l3v2_round_trip_restricted_mass_action():
    xml = export_sbml("toy_model", "Toy model", MODEL)
    assert 'level="3" version="2"' in xml
    parsed = import_sbml(xml)
    assert parsed["model_id"] == "toy_model"
    assert parsed["reactions"][0]["reactants"] == {"A": 1}
    assert parsed["reactions"][0]["stoichiometry"] == {"A": -1, "B": 1}

@pytest.mark.parametrize("xml", ["<not-sbml/>", "<!DOCTYPE x [<!ENTITY e SYSTEM 'file:///etc/passwd'>]><x>&e;</x>"])
def test_rejects_wrong_root_or_entity_declarations(xml):
    with pytest.raises(ValueError):
        import_sbml(xml)

def test_rejects_wrong_sbml_level():
    xml = export_sbml("toy_model", "Toy", MODEL).replace('level="3"', 'level="2"')
    with pytest.raises(ValueError, match="only SBML Level 3 Version 2"):
        import_sbml(xml)

def test_rejects_dynamic_compartment():
    xml = export_sbml("toy_model", "Toy", MODEL).replace('constant="true" size="1"', 'constant="false" size="1"')
    with pytest.raises(ValueError, match="dynamic compartments"):
        import_sbml(xml)

def test_rejects_document_over_limit():
    with pytest.raises(ValueError, match="exceeds 1 MB"):
        import_sbml(" " * 1_000_001)


@pytest.mark.parametrize("bad_val", ["inf", "-inf", "nan", "0", "-0.5"])
def test_rejects_nonfinite_or_nonpositive_kinetic_parameters(bad_val):
    xml = export_sbml("toy_model", "Toy", MODEL).replace('value="0.2"', f'value="{bad_val}"')
    with pytest.raises(ValueError, match="finite positive"):
        import_sbml(xml)


def test_rejects_nonfinite_species_exponent():
    xml = export_sbml("toy_model", "Toy", MODEL).replace(
        "<math:ci>A</math:ci>",
        "<math:apply><math:power/><math:ci>A</math:ci><math:cn>inf</math:cn></math:apply>",
    )
    with pytest.raises(ValueError, match="integer values"):
        import_sbml(xml)

def test_api_export_import_round_trip(synthetic_setup):
    payload = {
        "model_id": "SBML-ROUNDTRIP-001", "name": "SBML roundtrip synthetic", "version": "1.0",
        "purpose": "Test SBML interchange with a synthetic mass action network",
        "states": MODEL["states"], "parameters": MODEL["parameters"], "reactions": MODEL["reactions"],
        "linked_mechanism_codes": [],
    }
    created = synthetic_setup.post("/mechanistic-models", json=payload)
    assert created.status_code == 201, created.text
    exported = synthetic_setup.get("/mechanistic-models/SBML-ROUNDTRIP-001/sbml")
    assert exported.status_code == 200, exported.text
    assert "application/sbml+xml" in exported.headers["content-type"]
    imported = synthetic_setup.post("/mechanistic-models/import-sbml", content=exported.text, headers={"Content-Type": "application/xml"})
    assert imported.status_code == 201, imported.text
    assert imported.json()["definition"]["reactions"][0]["reaction_id"] == "A_to_B"
