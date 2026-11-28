import numpy as np, pytest
from medusa.domain import synthesis_predictive_vector_v446 as v

def test_vector_rectangle_familywise_alpha_and_arbitrary_coordinate_dependence():
    rng=np.random.default_rng(446); z=rng.normal(size=140); x=np.column_stack([z,.5*z+rng.normal(0,.2,140),rng.normal(0,.5,140)])
    r=v.simultaneous_vector_catoni_rectangle(x,coordinate_names=['a','b','c'],moment_upper_bounds=[1.1,.3,.3],bound_sources=['analytic coordinate bound A','analytic coordinate bound B','analytic coordinate bound C'],predeclared=True,evaluation_times=[50,100,140],reference_means=[0,0,0])
    assert r['alpha_per_coordinate']==pytest.approx(.05/3)
    assert all(z['contains_reference_vector_for_validation_only'] for z in r['simultaneous_rectangles'])

def test_vector_rectangle_supports_different_coordinate_p_bounds():
    rng=np.random.default_rng(447); x=np.column_stack([rng.normal(size=100),rng.standard_t(1.6,100)])
    r=v.simultaneous_vector_catoni_rectangle(x,coordinate_names=['finite','heavy'],moment_order=1.3,moment_upper_bounds=[2.0,5.0],bound_sources=['known p moment A','known p moment B'],predeclared=True,evaluation_times=[100])
    assert r['dimension']==2 and r['familywise_confidence_level']==pytest.approx(.95)

def test_vector_rectangle_rejects_dimension_and_duplicate_names():
    with pytest.raises(ValueError): v.simultaneous_vector_catoni_rectangle(np.ones((5,2)),coordinate_names=['x'],moment_upper_bounds=[1],bound_sources=['analytic source'],predeclared=True)
    with pytest.raises(ValueError): v.simultaneous_vector_catoni_rectangle(np.ones((5,2)),coordinate_names=['x','x'],moment_upper_bounds=[1,1],bound_sources=['analytic source','analytic source'],predeclared=True)

def test_vector_rectangle_requires_predeclared_coordinate_bounds():
    with pytest.raises(ValueError,match='predeclared'): v.simultaneous_vector_catoni_rectangle(np.ones((5,2)),coordinate_names=['x','y'],moment_upper_bounds=[1,1],bound_sources=['analytic source','analytic source'],predeclared=False)
