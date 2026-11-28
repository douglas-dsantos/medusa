import numpy as np, pytest
from medusa.domain import synthesis_predictive_contrasts_v447 as v

def test_simultaneous_contrast_sequences_use_direct_endpoint_bounds():
    rng=np.random.default_rng(447); losses=rng.normal(size=(120,3))
    c=np.array([[1,-1,0],[1,0,-1]])
    r=v.simultaneous_contrast_sequences(losses,contrast_matrix=c,contrast_labels=['A_vs_B','A_vs_C'],moment_upper_bounds=[2.2,2.2],bound_sources=['analytic direct contrast bound AB','analytic direct contrast bound AC'],predeclared=True,evaluation_times=[40,80,120])
    assert r['contrast_count']==2 and r['alpha_per_contrast']==pytest.approx(.025)
    assert len(r['contrasts'])==2

def test_contrast_engine_rejects_missing_bound_and_zero_contrast():
    x=np.ones((10,2))
    with pytest.raises(ValueError,match='one direct bound'): v.simultaneous_contrast_sequences(x,contrast_matrix=[[1,-1],[1,0]],contrast_labels=['a','b'],moment_upper_bounds=[2],bound_sources=['analytic bound'],predeclared=True)
    with pytest.raises(ValueError,match='zero contrast'): v.simultaneous_contrast_sequences(x,contrast_matrix=[[0,0]],contrast_labels=['zero'],moment_upper_bounds=[2],bound_sources=['analytic bound'],predeclared=True)

def test_contrast_engine_requires_unique_labels_and_predeclared_protocol():
    x=np.ones((10,2))
    with pytest.raises(ValueError): v.simultaneous_contrast_sequences(x,contrast_matrix=[[1,-1],[1,1]],contrast_labels=['a','a'],moment_upper_bounds=[2,2],bound_sources=['analytic bound','analytic bound'],predeclared=True)
    with pytest.raises(ValueError,match='predeclared'): v.simultaneous_contrast_sequences(x,contrast_matrix=[[1,-1]],contrast_labels=['a'],moment_upper_bounds=[2],bound_sources=['analytic bound'],predeclared=False)
