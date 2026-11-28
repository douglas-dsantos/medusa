import copy
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compare_reference_outputs_v434.py"
SPEC = importlib.util.spec_from_file_location("compare_reference_outputs_v434", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def _fixture_pair():
    py = {
        "schema": "medusa.v434.python-reference-fixture.v1",
        "fixture": {
            "dataset_class": "synthetic", "seed": 3141592,
            "effects": [0.1, 0.2, 0.3], "standard_errors": [0.1, 0.2, 0.3],
        },
        "configuration": {"confidence_level": 95},
        "software": {"python": "3.13"},
        "nagashima": {"interval": {"lower": -1.0, "upper": 1.0}},
        "pcd_full": {"lower": -1.1, "upper": 1.1},
        "hts_dl": {"lower": -1.2, "upper": 1.2},
        "partlett_riley_hk": {"lower": -1.3, "upper": 1.3},
    }
    r = {
        "schema": "medusa.v434.external-r-reference.v1",
        "fixture": {
            "dataset_class": "synthetic", "seed": 3141592,
            "confidence_level": 95,
            "effects": [0.1, 0.2, 0.3], "standard_errors": [0.1, 0.2, 0.3],
        },
        "execution": {"external_reference_executed": True, "r_version": "R 4.x"},
        "pimeta": {
            "package_version": "0.1", "nagashima_bootstrap": {"lower": -1.0, "upper": 1.0},
            "hts_dl": {"lower": -1.2, "upper": 1.2},
            "partlett_riley_hk": {"lower": -1.3, "upper": 1.3},
        },
        "edgemeta": {"package_version": "0.1", "prediction_interval": [-1.1, 1.1]},
    }
    return py, r


def test_reference_comparator_passes_when_all_endpoints_meet_tolerance():
    py, r = _fixture_pair()
    report = MODULE.compare_outputs(py, r, absolute_tolerance=1e-8, relative_tolerance=0.0)
    assert report["status"] == "pass"
    assert len(report["comparisons"]) == 4


def test_reference_comparator_fails_when_any_endpoint_exceeds_tolerance():
    py, r = _fixture_pair()
    r["pimeta"]["nagashima_bootstrap"]["upper"] = 1.2
    report = MODULE.compare_outputs(py, r, absolute_tolerance=0.01, relative_tolerance=0.0)
    assert report["status"] == "fail"
    assert report["comparisons"]["nagashima_pimeta"]["status"] == "fail"


def test_reference_comparator_rejects_unverified_or_non_synthetic_r_output():
    py, r = _fixture_pair()
    r["execution"]["external_reference_executed"] = False
    with pytest.raises(ValueError):
        MODULE.compare_outputs(py, r, absolute_tolerance=0.01, relative_tolerance=0.0)
    py, r = _fixture_pair()
    r["fixture"]["dataset_class"] = "observed"
    with pytest.raises(ValueError):
        MODULE.compare_outputs(py, r, absolute_tolerance=0.01, relative_tolerance=0.0)
