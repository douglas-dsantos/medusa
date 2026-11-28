from medusa.domain import synthesis_predictive_shift_eval_v460 as m
def test_shift_detection_metrics_are_returned():
 null=[[.9]*30 for _ in range(20)]; alt=[[.9]*9+[.001]*21 for _ in range(20)]
 r=m.evaluate_shift_streams(null,alt,change_time=10,alpha=.05,betting_fraction=.5)
 assert r['empirical_false_alarm_probability']==0 and r['empirical_detection_probability_after_change']==1
def test_shift_pilot_reproducible():
 a=m.simulate_shift_scenarios(n_streams=20,horizon=40,change_time=21,seed=123); b=m.simulate_shift_scenarios(n_streams=20,horizon=40,change_time=21,seed=123)
 assert a['empirical_detection_probability_after_change']==b['empirical_detection_probability_after_change']
def test_empty_or_inconsistent_streams_rejected():
 import pytest
 with pytest.raises(ValueError): m.evaluate_shift_streams([],[[.2]],change_time=1)
 with pytest.raises(ValueError): m.evaluate_shift_streams([[.2]],[[.2,.3]],change_time=1)
