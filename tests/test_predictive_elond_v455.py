import math, pytest
from medusa.domain import synthesis_predictive_elond_v455 as m
def test_default_weights_sum_to_one_and_e_lond_steps():
 w=m.default_discount_weights(10000); assert sum(w)<1 and sum(w)>.999
 r=m.e_lond_online_fdr([100,0.1,150],alpha=.05); assert r['discoveries']==[1,3] and r['rows'][1]['test_level']<.05
def test_arbitrary_dependence_is_not_assumed_and_validity_is_attested():
 r=m.e_lond_online_fdr([2,3,4],alpha=.05); assert 'arbitrary cross-hypothesis dependence' in r['guarantee']
def test_randomized_requires_valid_uniforms():
 with pytest.raises(ValueError): m.e_lond_online_fdr([1,2],uniforms=[.2,0])
 r=m.e_lond_online_fdr([100,100],uniforms=[.5,.8]); assert r['method']=='Ue-LOND'
def test_p_to_e_calibrator_is_validated():
 e=m.calibrate_p_to_e(.01,alpha=.05,gamma_t=.2,time_index=5); assert math.isfinite(e) and e>0
 with pytest.raises(ValueError): m.calibrate_p_to_e(1.1,alpha=.05,gamma_t=.2,time_index=5)
