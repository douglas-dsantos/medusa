from datetime import datetime, timezone

import pytest



def _build_age_cohort(client):
    assert client.post("/datasets", json={
        "dataset_id": "DATASET-AGE-API", "name": "Synthetic age cohort", "version": "1.0",
        "source_type": "synthetic", "access_status": "approved",
    }).status_code == 201
    assert client.post("/methods", json={
        "method_id": "METHOD-AGE-API", "name": "Synthetic method", "method_type": "software_fixture",
    }).status_code == 201
    for code, name, unit, scale in [
        ("AGE_API_YEARS", "Age fixture", "year", "organism"),
        ("AGE_API_FEATURE", "Feature fixture", "arbitrary_unit", "organ"),
    ]:
        response = client.post("/variables", json={
            "variable_code": code, "domain_id": "DOM-001", "display_name": name,
            "canonical_unit": unit, "allowed_units": [unit],
            "context_of_use": "Synthetic software testing only", "biological_scale": scale,
            "is_demo_only": True,
        })
        assert response.status_code == 201, response.text
    measurement_ids = []
    for index in range(12):
        subject_id = f"SUBJ-AGE-API-{index + 1:03d}"
        response = client.post("/subjects", json={
            "subject_id": subject_id, "dataset_id": "DATASET-AGE-API",
        })
        assert response.status_code == 201, response.text
        for code, value, unit in [
            ("AGE_API_YEARS", 25 + index * 3, "year"),
            ("AGE_API_FEATURE", 2 + index * 1.5, "arbitrary_unit"),
        ]:
            measurement_id = f"MEA-AGE-API-{code}-{index:03d}"
            response = client.post("/measurements", json={
                "measurement_id": measurement_id,
                "subject_id": subject_id,
                "dataset_id": "DATASET-AGE-API",
                "domain_id": "DOM-001",
                "variable_code": code,
                "value": value,
                "unit": unit,
                "observed_at": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
                "method_id": "METHOD-AGE-API",
                "provenance": "observed",
                "quality_status": "valid",
            })
            assert response.status_code == 201, response.text
            measurement_ids.append(measurement_id)
    return measurement_ids


def test_intelligence_registry_and_api_report_persistence(client):
    registry = client.get("/intelligence-engines")
    assert registry.status_code == 200
    assert {x["engine_name"] for x in registry.json()["engines"]} == {
        "age", "molecular", "cell", "tissue", "organ", "network", "causal", "longitudinal"
    }

    ids = _build_age_cohort(client)
    response = client.post("/intelligence-runs", json={
        "run_id": "INTEL-AGE-API-001",
        "engine_name": "age",
        "dataset_id": "DATASET-AGE-API",
        "measurement_ids": ids,
        "parameters": {"age_variable_code": "AGE_API_YEARS", "target_variable_codes": ["AGE_API_FEATURE"]},
    })
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["run_status"] == "completed"
    assert data["report"]["biological_age_estimate_created"] is False
    assert len(data["input_digest"]) == 64
    assert len(data["report_digest"]) == 64

    read = client.get("/intelligence-runs/INTEL-AGE-API-001")
    assert read.status_code == 200
    assert read.json()["report_digest"] == data["report_digest"]
    # An identical rerun is retained as a distinct execution; content digests may match.
    second = client.post("/intelligence-runs", json={
        "run_id": "INTEL-AGE-API-002",
        "engine_name": "age",
        "dataset_id": "DATASET-AGE-API",
        "measurement_ids": ids,
        "parameters": {"age_variable_code": "AGE_API_YEARS", "target_variable_codes": ["AGE_API_FEATURE"]},
    })
    assert second.status_code == 201, second.text
    assert second.json()["report_digest"] == data["report_digest"]
    listed = client.get("/intelligence-runs?engine_name=age")
    assert listed.status_code == 200
    assert listed.json()["total_returned"] == 2


def test_intelligence_api_rejects_non_synthetic_dataset(client):
    response = client.post("/datasets", json={
        "dataset_id": "DATASET-NON-SYN-API", "name": "Non synthetic", "version": "1.0",
        "source_type": "public_authorized", "access_status": "approved",
        "authorization_reference": "NOT-USED-IN-THIS-PROTOTYPE",
    })
    assert response.status_code == 403
    assert "Non-synthetic" in response.text or "non-synthetic" in response.text.lower()


def test_intelligence_api_rejects_duplicate_measurement_ids(client):
    response = client.post("/intelligence-runs", json={
        "run_id": "INTEL-DUP-API-001", "engine_name": "organ",
        "dataset_id": "DATASET-SYN-001", "measurement_ids": ["M1", "M1"],
        "parameters": {"domain_id": "DOM-001"},
    })
    assert response.status_code == 422


def test_intelligence_report_is_immutable_through_orm():
    import pytest
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from medusa.database import Base
    from medusa.domain.models import Dataset, IntelligenceReport

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            db.add(Dataset(dataset_id="DATASET-IMMUTABLE", name="Synthetic", version="1", source_type="synthetic", access_status="approved"))
            db.add(IntelligenceReport(
                run_id="INTEL-IMMUTABLE-001", engine_name="molecular", engine_version="0.1.0",
                dataset_id="DATASET-IMMUTABLE", input_measurement_ids=[], parameters={},
                run_status="completed", input_digest="a" * 64, report_digest="b" * 64,
                report_payload={"status": "completed"}, requested_by="test",
            ))
            db.commit()
            record = db.get(IntelligenceReport, "INTEL-IMMUTABLE-001")
            record.report_payload = {"status": "changed"}
            with pytest.raises(ValueError, match="append-only"):
                db.commit()
            db.rollback()
            record = db.get(IntelligenceReport, "INTEL-IMMUTABLE-001")
            db.delete(record)
            with pytest.raises(ValueError, match="append-only"):
                db.commit()
            db.rollback()
    finally:
        engine.dispose()


def test_longitudinal_engine_api_persists_individual_trajectories(client):
    from datetime import timedelta

    assert client.post("/datasets", json={
        "dataset_id": "DATASET-LONG-API", "name": "Synthetic longitudinal cohort", "version": "1.0",
        "source_type": "synthetic", "access_status": "approved",
    }).status_code == 201
    assert client.post("/methods", json={
        "method_id": "METHOD-LONG-API", "name": "Synthetic longitudinal method", "method_type": "software_fixture",
        "method_version": "1.2.0",
    }).status_code == 201
    assert client.post("/variables", json={
        "variable_code": "LONG_API_FEATURE", "domain_id": "DOM-001",
        "display_name": "Synthetic longitudinal feature", "canonical_unit": "a.u.",
        "allowed_units": ["a.u."], "context_of_use": "Synthetic software testing only",
        "biological_scale": "tissue", "is_demo_only": True,
    }).status_code == 201

    measurement_ids = []
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for subject_index in range(5):
        subject_id = f"SUBJ-LONG-API-{subject_index:02d}"
        response = client.post("/subjects", json={
            "subject_id": subject_id, "dataset_id": "DATASET-LONG-API",
        })
        assert response.status_code == 201, response.text
        for visit_index, day in enumerate((0, 30, 90)):
            measurement_id = f"MEA-LONG-API-{subject_index:02d}-{visit_index:02d}"
            visit_id = f"VISIT-LONG-API-{subject_index:02d}-{visit_index:02d}"
            visit_time = (base + timedelta(days=day)).isoformat()
            visit_response = client.post("/visits", json={
                "visit_id": visit_id,
                "subject_id": subject_id,
                "dataset_id": "DATASET-LONG-API",
                "visit_code": f"V{visit_index}",
                "visit_label": f"Synthetic follow-up {visit_index}",
                "planned_at": visit_time,
                "actual_at": visit_time,
                "visit_status": "completed",
                "window_start_at": (base + timedelta(days=day - 1)).isoformat(),
                "window_end_at": (base + timedelta(days=day + 1)).isoformat(),
            })
            assert visit_response.status_code == 201, visit_response.text
            response = client.post("/measurements", json={
                "measurement_id": measurement_id,
                "subject_id": subject_id,
                "dataset_id": "DATASET-LONG-API",
                "visit_id": visit_id,
                "domain_id": "DOM-001",
                "variable_code": "LONG_API_FEATURE",
                "value": 10 + subject_index + day * 0.01,
                "unit": "a.u.",
                "observed_at": (base + timedelta(days=day)).isoformat(),
                "method_id": "METHOD-LONG-API",
                "provenance": "observed",
                "quality_status": "valid",
            })
            assert response.status_code == 201, response.text
            measurement_ids.append(measurement_id)

    response = client.post("/intelligence-runs", json={
        "run_id": "INTEL-LONG-API-001",
        "engine_name": "longitudinal",
        "dataset_id": "DATASET-LONG-API",
        "measurement_ids": measurement_ids,
        "parameters": {
            "variable_codes": ["LONG_API_FEATURE"],
            "minimum_distinct_timepoints": 3,
            "bootstrap_replicates": 300,
            "bootstrap_seed": 123,
        },
    })
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["run_status"] == "completed"
    assert data["engine_version"] == "0.2.0"
    feature = data["report"]["features"][0]
    assert feature["subject_count_with_estimable_trajectory"] == 5
    assert feature["individual_slope_distribution_per_day"]["median"] == pytest.approx(0.01)
    assert feature["measurement_method_version_counts"] == {"1.2.0": 15}
    assert data["report"]["visit_registry_summary"]["visit_count"] == 15
    assert data["report"]["visit_registry_summary"]["status_counts"]["completed"] == 15
    assert len(data["report_digest"]) == 64

    read = client.get("/intelligence-runs/INTEL-LONG-API-001")
    assert read.status_code == 200
    assert read.json()["report_digest"] == data["report_digest"]


def test_longitudinal_engine_api_marks_no_estimable_trajectories_as_insufficient(client):
    from datetime import timedelta

    assert client.post("/datasets", json={
        "dataset_id": "DATASET-LONG-SMALL", "name": "Synthetic small longitudinal cohort", "version": "1.0",
        "source_type": "synthetic", "access_status": "approved",
    }).status_code == 201
    assert client.post("/methods", json={
        "method_id": "METHOD-LONG-SMALL", "name": "Synthetic method", "method_type": "software_fixture",
    }).status_code == 201
    assert client.post("/variables", json={
        "variable_code": "LONG_SMALL_FEATURE", "domain_id": "DOM-001",
        "display_name": "Synthetic small feature", "canonical_unit": "a.u.",
        "allowed_units": ["a.u."], "context_of_use": "Synthetic software testing only",
        "biological_scale": "tissue", "is_demo_only": True,
    }).status_code == 201
    assert client.post("/subjects", json={
        "subject_id": "SUBJ-LONG-SMALL", "dataset_id": "DATASET-LONG-SMALL",
    }).status_code == 201

    ids = []
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i, day in enumerate((0, 30)):
        measurement_id = f"MEA-LONG-SMALL-{i}"
        response = client.post("/measurements", json={
            "measurement_id": measurement_id,
            "subject_id": "SUBJ-LONG-SMALL",
            "dataset_id": "DATASET-LONG-SMALL",
            "domain_id": "DOM-001",
            "variable_code": "LONG_SMALL_FEATURE",
            "value": float(i + 1),
            "unit": "a.u.",
            "observed_at": (base + timedelta(days=day)).isoformat(),
            "method_id": "METHOD-LONG-SMALL",
            "provenance": "observed",
            "quality_status": "valid",
        })
        assert response.status_code == 201, response.text
        ids.append(measurement_id)

    response = client.post("/intelligence-runs", json={
        "run_id": "INTEL-LONG-INSUFFICIENT-001",
        "engine_name": "longitudinal",
        "dataset_id": "DATASET-LONG-SMALL",
        "measurement_ids": ids,
        "parameters": {"variable_codes": ["LONG_SMALL_FEATURE"]},
    })
    assert response.status_code == 201, response.text
    assert response.json()["run_status"] == "insufficient_sample"
