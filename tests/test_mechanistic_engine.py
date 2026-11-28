import pytest

from medusa.mechanistic.engine import run_mechanistic_model

MODEL = {
    "states": [
        {"name": "A", "unit": "a.u."},
        {"name": "B", "unit": "a.u."},
        {"name": "C", "unit": "a.u."},
    ],
    "parameters": [
        {"name": "k1", "unit": "1/time", "default_value": 0.5, "lower_bound": 0.0, "upper_bound": 2.0},
        {"name": "k2", "unit": "1/time", "default_value": 0.2, "lower_bound": 0.0, "upper_bound": 2.0},
    ],
    "time_unit": "time",
    "reactions": [
        {"reaction_id": "A_to_B", "rate_parameter": "k1", "reactants": {"A": 1}, "stoichiometry": {"A": -1, "B": 1}},
        {"reaction_id": "B_to_C", "rate_parameter": "k2", "reactants": {"B": 1}, "stoichiometry": {"B": -1, "C": 1}},
    ],
}


def test_mass_action_chain_is_deterministic_and_conserves_total():
    kwargs = dict(
        initial_conditions={"A": 1.0, "B": 0.0, "C": 0.0},
        parameter_values={},
        timepoints=[0, 1, 2, 3, 4, 5, 6],
    )
    first = run_mechanistic_model(MODEL, **kwargs)
    second = run_mechanistic_model(MODEL, **kwargs)
    assert first == second
    for point in first["trajectory"]:
        assert sum(point[name] for name in ("A", "B", "C")) == pytest.approx(1.0, abs=1e-6)
    assert first["trajectory"][-1]["A"] < first["trajectory"][0]["A"]
    assert first["trajectory"][-1]["C"] > first["trajectory"][0]["C"]
    assert first["synthetic_only"] is True
    assert first["sensitivity_matrix_screen"]["structural_identifiability_assessed"] is False


def test_input_contract_rejects_unknown_state_and_unordered_timepoints():
    with pytest.raises(ValueError, match="exactly"):
        run_mechanistic_model(
            MODEL, initial_conditions={"A": 1.0}, parameter_values={}, timepoints=[0, 1, 2]
        )
    with pytest.raises(ValueError, match="strictly increasing"):
        run_mechanistic_model(
            MODEL, initial_conditions={"A": 1.0, "B": 0.0, "C": 0.0},
            parameter_values={}, timepoints=[0, 2, 1]
        )


def test_local_sensitivity_is_ranked_without_identifiability_claim():
    report = run_mechanistic_model(
        MODEL, initial_conditions={"A": 1.0, "B": 0.0, "C": 0.0},
        parameter_values={}, timepoints=[0, 0.5, 1, 2, 3, 5, 8]
    )
    screen = report["sensitivity_matrix_screen"]
    assert screen["parameter_count"] == 2
    assert screen["numerical_rank"] >= 1
    assert screen["formal_identifiability_claim"] is False
    assert set(report["local_sensitivity"]) == {"k1", "k2"}


def test_mechanistic_registry_records_are_append_only_in_orm():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from medusa.database import Base
    from medusa.domain.models import Dataset, MechanisticModelRecord
    from datetime import datetime, timezone

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            db.add(Dataset(
                dataset_id="DATASET-MECH-IMMUTABLE", name="Synthetic", version="1",
                source_type="synthetic", access_status="approved",
            ))
            db.add(MechanisticModelRecord(
                model_id="MECH-IMMUTABLE-001", name="Immutable model", version="0.1",
                purpose="Test append-only model registry behavior", definition_json={"states": []},
                definition_digest="f" * 64, linked_mechanism_codes=[], engine_version="0.2.0",
                created_by="test", created_at=datetime.now(timezone.utc),
            ))
            db.commit()
            record = db.get(MechanisticModelRecord, "MECH-IMMUTABLE-001")
            record.purpose = "changed"
            with pytest.raises(ValueError, match="append-only"):
                db.commit()
            db.rollback()
            record = db.get(MechanisticModelRecord, "MECH-IMMUTABLE-001")
            db.delete(record)
            with pytest.raises(ValueError, match="append-only"):
                db.commit()
            db.rollback()
    finally:
        engine.dispose()
