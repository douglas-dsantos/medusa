import pytest
from medusa.domain import synthesis_predictive_fdrsup_v456 as m
def test_admissible_adjuster_integral_identity_numerically():
 import scipy.integrate as si
 val=si.quad(lambda u:2*u*m.sqrt_minus_one_adjuster(1/(u*u)),0,1,epsabs=1e-10)[0]
 assert abs(val-1)<1e-3
def test_adjusted_running_maxima_are_monotone_and_carefree():
 e={'a':[1,1.2,2,1.5,5],'b':[1,1.1,1.1,3,2]}; r=m.adjusted_maximum_e_bh(e,alpha=.2,common_filtration_id='shared-F')
 sets=[set(x['rejected']) for x in r['rows']]
 assert all(a<=b for a,b in zip(sets,sets[1:])) and r['fdr_sup_bound']==.2
def test_reject_incompatible_filtration_and_processes():
 with pytest.raises(ValueError): m.adjusted_maximum_e_bh({'a':[1,2],'b':[1,2]},common_filtration_id='')
 with pytest.raises(ValueError): m.adjusted_maximum_e_bh({'a':[.9,2],'b':[1,2]},common_filtration_id='shared')
 with pytest.raises(ValueError): m.adjusted_maximum_e_bh({'a':[1,2],'b':[1,2,3]},common_filtration_id='shared')
def test_naive_procedure_explicitly_disallowed():
 assert not m.naive_running_max_e_bh_is_valid()['inference_authorized']
