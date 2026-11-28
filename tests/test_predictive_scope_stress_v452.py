from medusa.domain import synthesis_predictive_scope_stress_v452 as v

def test_assumption_stress_marks_mean_drift_and_ar1_as_out_of_scope():
    r=v.run_assumption_violation_stress(streams_per_scenario=20,max_time=20,seed=452)
    by={x['scenario']:x for x in r['scenarios']}
    assert by['valid_iid_common_mean']['assumptions_satisfied_by_design'] is True
    assert by['mean_drift']['assumptions_satisfied_by_design'] is False
    assert by['ar1_conditional_dependence']['assumptions_satisfied_by_design'] is False

def test_assumption_stress_is_deterministic():
    assert v.run_assumption_violation_stress(streams_per_scenario=20,max_time=20,seed=2)==v.run_assumption_violation_stress(streams_per_scenario=20,max_time=20,seed=2)

def test_stress_rejects_too_few_streams():
    import pytest
    with pytest.raises(ValueError): v.run_assumption_violation_stress(streams_per_scenario=2,max_time=20)
