import numpy as np, pytest
from medusa.domain import synthesis_predictive_covariate_bounds_v451 as v

def test_covariate_bound_schedule_is_deterministic_and_positive():
    z=np.linspace(0,2,100); a=v.build_predictable_bound_schedule(z,moment_order=2,rule='intercept_plus_square',intercept=.5,slope=.2,bound_source='analytic conditional variance envelope based on pre-outcome covariates',predeclared=True)
    assert len(a['bounds'])==100 and min(a['bounds'])>=.5

def test_predictable_covariate_schedule_runs_catoni_sequence():
    rng=np.random.default_rng(451); z=np.linspace(.5,1.2,100); x=rng.normal(0,z)
    r=v.run_with_predictable_covariate_bounds(x,z,moment_order=2,rule='intercept_plus_square',intercept=.01,slope=1.1,bound_source='analytic normal conditional variance from predeclared scales',predeclared=True,evaluation_times=[50,100])
    assert len(r['confidence_sequence']['points'])==2

def test_covariate_bound_builder_rejects_unregistered_rule_and_bad_lengths():
    with pytest.raises(ValueError): v.build_predictable_bound_schedule([1],moment_order=2,rule='custom python expression',intercept=1,slope=1,bound_source='analytic source',predeclared=True)
    with pytest.raises(ValueError): v.run_with_predictable_covariate_bounds([1,2],[1],moment_order=2,rule='intercept_plus_square',intercept=1,slope=1,bound_source='analytic source',predeclared=True)

def test_covariate_bound_requires_predeclaration():
    with pytest.raises(ValueError,match='predeclared'): v.build_predictable_bound_schedule([1],moment_order=2,rule='intercept_plus_square',intercept=1,slope=1,bound_source='analytic source',predeclared=False)
