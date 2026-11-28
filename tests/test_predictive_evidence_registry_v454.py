import hashlib, copy, pytest
from medusa.domain import synthesis_predictive_evidence_registry_v454 as m
D=lambda s: hashlib.sha256(s.encode()).hexdigest()
def reg(): return m.create_registry(protocol_digest=D('p'), filtration_id='common-filtration-1', hypotheses=[{'hypothesis_id':'h1','description':'test null for synthetic endpoint','null_digest':D('h1')}], preregistered=True)
def test_append_and_verify_chain():
 r=reg(); m.append_evidence_event(r,hypothesis_id='h1',time_index=1,e_process_value=1.0,information_set_digest=D('i1'),filtration_id='common-filtration-1',conditional_validity_attested=True); m.append_evidence_event(r,hypothesis_id='h1',time_index=2,e_process_value=5.0,information_set_digest=D('i2'),filtration_id='common-filtration-1',conditional_validity_attested=True); v=m.verify_registry(r); assert v['valid'] and v['running_maxima']['h1']==5 and v['anytime_p_values']['h1']==.2
def test_reject_unregistered_or_nonmonotone_or_wrong_filtration():
 r=reg()
 with pytest.raises(ValueError): m.append_evidence_event(r,hypothesis_id='h2',time_index=1,e_process_value=1,information_set_digest=D('i'),filtration_id='common-filtration-1',conditional_validity_attested=True)
 m.append_evidence_event(r,hypothesis_id='h1',time_index=2,e_process_value=1,information_set_digest=D('i'),filtration_id='common-filtration-1',conditional_validity_attested=True)
 with pytest.raises(ValueError): m.append_evidence_event(r,hypothesis_id='h1',time_index=2,e_process_value=1,information_set_digest=D('i'),filtration_id='common-filtration-1',conditional_validity_attested=True)
 with pytest.raises(ValueError): m.append_evidence_event(r,hypothesis_id='h1',time_index=3,e_process_value=1,information_set_digest=D('i'),filtration_id='other',conditional_validity_attested=True)
def test_tamper_detected():
 r=reg(); m.append_evidence_event(r,hypothesis_id='h1',time_index=1,e_process_value=2,information_set_digest=D('i'),filtration_id='common-filtration-1',conditional_validity_attested=True); r['events'][0]['e_process_value']=99
 with pytest.raises(ValueError): m.verify_registry(r)
def test_preregistration_and_hash_validation():
 with pytest.raises(ValueError): m.create_registry(protocol_digest='bad',filtration_id='f',hypotheses=[],preregistered=True)
 with pytest.raises(ValueError): m.create_registry(protocol_digest=D('p'),filtration_id='f',hypotheses=[{'hypothesis_id':'a','description':'enough words here','null_digest':D('n')}],preregistered=False)
