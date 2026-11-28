from __future__ import annotations
import numpy as np
import pytest
from medusa.domain import synthesis_predictive_stitched_v444 as v444

def test_geometric_epochs_cover_stream_once_and_double():
    e=v444.geometric_epochs(20)
    assert e==[(0,1),(1,3),(3,7),(7,15),(15,20)]
    flat=[i for a,b in e for i in range(a,b)]
    assert flat==list(range(20))

def test_epoch_alpha_weights_are_positive_and_sum_below_one():
    w=v444.epoch_alpha_weights(20)
    assert np.all(w>0)
    assert w.sum()<1.0
    assert w.sum()>0.97

def test_stitched_sequence_contains_reference_mean_for_normal_stream():
    x=np.random.default_rng(444).normal(0,0.5,100)
    r=v444.stitched_catoni_confidence_sequence(
        x,alpha=.05,moment_order=2,moment_upper_bounds=0.3,
        bound_source="Known analytic normal variance envelope from synthetic generator",predeclared=True,
        evaluation_times=[1,5,10,25,50,100],reference_mean=0.0)
    assert r["application_version"]=="4.44.0"
    assert all(p["contains_reference_mean_for_validation_only"] is True for p in r["points"])
    assert r["alpha_weight_sum"]<=1.0
    assert all("epoch_predeclared_max_bound" in ep for ep in r["points"][0]["epoch_intersections"])

def test_open_epoch_tuning_is_locked_to_full_predeclared_bound_envelope():
    x=np.array([0.2, -0.1, 0.3, -0.2, 0.1])
    bounds=[1.0, 2.0, 9.0, 3.0, 4.0]
    r=v444.stitched_catoni_confidence_sequence(
        x,alpha=.05,moment_order=2,moment_upper_bounds=bounds,
        bound_source="predeclared full-epoch analytic moment envelope",predeclared=True,
        evaluation_times=[2])
    second_epoch=r["points"][0]["epoch_intersections"][1]
    assert second_epoch["epoch_predeclared_max_bound"]==9.0

def test_stitched_p_catoni_supports_finite_p_moment_infinite_variance():
    x=np.random.default_rng(445).standard_t(1.6,160)
    r=v444.stitched_catoni_confidence_sequence(
        x,alpha=.05,moment_order=1.3,moment_upper_bounds=5.0,
        bound_source="Predeclared analytic p=1.3 moment envelope for Student-t(1.6) generator",predeclared=True,
        evaluation_times=[20,80,160],reference_mean=0.0)
    assert len(r["epochs"])>1
    assert all(p["lower"] is None or p["lower"]<=p["upper"] for p in r["points"])

def test_stitched_rejects_unpredeclared_or_malformed_bounds():
    with pytest.raises(ValueError,match="predeclared"):
        v444.stitched_catoni_confidence_sequence([1,2],moment_upper_bounds=2,bound_source="analytic source",predeclared=False)
    with pytest.raises(ValueError,match="length-n"):
        v444.stitched_catoni_confidence_sequence([1,2,3],moment_upper_bounds=[1,2],bound_source="analytic source",predeclared=True)
