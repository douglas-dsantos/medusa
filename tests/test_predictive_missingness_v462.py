import numpy as np, pytest
from medusa.domain import synthesis_predictive_missingness_v462 as m
def test_diagnostics_distinguish_never_and_dropout():
 X=np.array([[0],[1],[2],[3],[4],[5]],float); r=m.response_diagnostics(X,[1,1,1,1,0,0],[1,0,1,0,0,0]); assert r['never_responders']==2 and r['dropouts_among_baseline_responders']==2 and r['followup_completers']==2
def test_two_stage_ipw_and_positivity():
 r=m.two_stage_ipw_mean([1,2,3,4],[1,1,1,0],[.8,.7,.9,.5],[.7,.8,.6,.5]); assert r['estimate']>0 and r['effective_sample_size']<=3+1e-9
 with pytest.raises(ValueError): m.two_stage_ipw_mean([1,2],[1,1],[0,.5],[.5,.5])
def test_delta_tipping_point():
 r=m.tipping_point_delta(observed_mean=2,predicted_missing_mean=1,missing_fraction=.5,delta_grid=[-4,-2,0,2,4],decision_threshold=0,direction='above'); assert len(r['adjusted_estimates'])==5 and r['tipping_point_found_within_grid']
def test_invalid_indicators_and_unsorted_grid_rejected():
 with pytest.raises(ValueError): m.response_diagnostics([[1],[2]],[0,1],[1,1])
 with pytest.raises(ValueError): m.tipping_point_delta(observed_mean=1,predicted_missing_mean=1,missing_fraction=.2,delta_grid=[0,2,1])
