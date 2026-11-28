import pytest
from medusa.domain import synthesis_predictive_dependent_fwer_v458 as m
def test_finite_sample_e_process_spending():
 r=m.fwer_from_e_processes({'a':[1,1,50],'b':[1,2,4]},alpha=.05,weights=[.5,.5]); assert r['hypotheses'][0]['rejected'] and r['fwer_bound']==.05
def test_e_process_requirements_and_weight_budget():
 with pytest.raises(ValueError): m.fwer_from_e_processes({'a':[0,2]},weights=[1])
 with pytest.raises(ValueError): m.fwer_from_e_processes({'a':[1,2],'b':[1,2]},weights=[.8,.8])
def test_asymptotic_track_is_not_finite_sample():
 r=m.asymptotic_online_fwer_from_z([2,3],weights=[.5,.5]); assert 'asymptotic only' in r['fwer_claim'] and not r['reference_method_reproduced']
def test_correlated_null_simulation_runs():
 r=m.simulate_correlated_null_z(n_simulations=200,n_hypotheses=3,correlation=.3); assert 0<=r['empirical_fwer']<=1 and r['mcse']>=0
