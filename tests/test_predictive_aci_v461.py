import numpy as np, pytest
from medusa.domain import synthesis_predictive_aci_v461 as m
def test_aci_long_run_bound_and_update_identity():
 r=m.run_aci([0.1,3,0.2,0.3],[0,1,2,3,4,5,6,7,8,9],target_miscoverage=.2,gamma=.01)
 assert r['processed']==4 and abs(r['alpha_terminal']-(r['initial_alpha']+r['gamma']*(r['target_miscoverage']*4-r['miscoverage_count'])))<1e-12
 assert r['pathwise_long_run_miscoverage_upper_bound']>=r['empirical_miscoverage']
def test_aci_stops_if_alpha_leaves_unit_interval():
 r=m.run_aci([100]*20,[0,1,2,3,4,5,6,7,8,9],target_miscoverage=.1,gamma=.5)
 assert r['stopped_at_alpha_boundary'] and r['processed']<20
def test_invalid_calibration_data_rejected():
 with pytest.raises(ValueError): m.run_aci([1],[1,2],gamma=.01)
