import numpy as np, pytest
from medusa.domain import synthesis_predictive_contamination_v448 as v

def test_zero_contamination_reproduces_observed_mean_interval():
    x=np.random.default_rng(448).normal(size=100)
    r=v.contamination_robust_mean_sequence(x,moment_upper_bounds=1.1,bound_source='analytic normal variance bound predeclared',predeclared=True,contamination_fraction_upper=0,contaminant_mean_bounds=(-2,2),evaluation_times=[100])
    p=r['clean_mean_identification_sequence'][0]; q=r['observed_mean_sequence']['points'][0]
    assert p['clean_mean_lower']==pytest.approx(q['lower']) and p['clean_mean_upper']==pytest.approx(q['upper'])

def test_contamination_bound_widens_clean_mean_identification_set():
    x=np.random.default_rng(449).normal(size=120)
    base=v.contamination_robust_mean_sequence(x,moment_upper_bounds=1.1,bound_source='analytic bound predeclared',predeclared=True,contamination_fraction_upper=0,contaminant_mean_bounds=(-3,3),evaluation_times=[120])
    robust=v.contamination_robust_mean_sequence(x,moment_upper_bounds=1.1,bound_source='analytic bound predeclared',predeclared=True,contamination_fraction_upper=.1,contaminant_mean_bounds=(-3,3),evaluation_times=[120])
    assert robust['clean_mean_identification_sequence'][0]['clean_mean_width']>=base['clean_mean_identification_sequence'][0]['clean_mean_width']

def test_contamination_rejects_invalid_fraction_or_bounds():
    with pytest.raises(ValueError): v.contamination_robust_mean_sequence([1,2],moment_upper_bounds=1,bound_source='analytic bound',predeclared=True,contamination_fraction_upper=1,contaminant_mean_bounds=(-1,1))
    with pytest.raises(ValueError): v.contamination_robust_mean_sequence([1,2],moment_upper_bounds=1,bound_source='analytic bound',predeclared=True,contamination_fraction_upper=.1,contaminant_mean_bounds=(2,1))

def test_contamination_model_requires_predeclaration():
    with pytest.raises(ValueError,match='predeclared'): v.contamination_robust_mean_sequence([1,2],moment_upper_bounds=1,bound_source='analytic bound',predeclared=False,contamination_fraction_upper=.1,contaminant_mean_bounds=(-1,1))
