from medusa.domain import synthesis_predictive_allprefix_v449 as v

def test_all_prefix_null_stress_is_deterministic_and_monitors_every_time():
    a=v.run_all_prefix_null_stress(streams_per_scenario=20,max_time=20,seed=449)
    b=v.run_all_prefix_null_stress(streams_per_scenario=20,max_time=20,seed=449)
    assert a==b and a['total_streams']==80
    assert all(x['streams']==20 for x in a['scenarios'])

def test_wilson_interval_contains_empirical_rate():
    lo,hi=v.wilson(3,50)
    assert lo<=.06<=hi

def test_all_prefix_stress_rejects_too_few_streams():
    import pytest
    with pytest.raises(ValueError): v.run_all_prefix_null_stress(streams_per_scenario=5,max_time=20)
