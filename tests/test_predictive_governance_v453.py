import hashlib
from medusa.domain import synthesis_predictive_governance_v453 as v

def evidence():
    return {k:True for k in v.REQUIRED}|{'requested_replications':100,'completed_replications':100,'valid_replications':100,'fit_failures':0,'endpoint_count':10,'familywise_alpha':.05,'protocol_digest':hashlib.sha256(b'protocol').hexdigest()}

def test_governance_gate_ready_but_external_pending_is_not_final_validation():
    r=v.assess_research_inference_readiness(evidence(),external_reference_status='pending')
    assert r['status']=='research_review_ready_external_replication_pending'
    assert not r['clinical_use_authorized'] and not r['production_pooling_authorized']

def test_governance_gate_blocks_unresolved_failures_and_incomplete_campaigns():
    e=evidence(); e['fit_failures']=1
    r=v.assess_research_inference_readiness(e)
    assert r['status']=='blocked' and 'zero_unresolved_fit_failures' in r['failed_checks']

def test_governance_gate_blocks_missing_multiplicity_and_bad_digest():
    e=evidence(); e['multiplicity_accounted']=False; e['protocol_digest']='bad'
    r=v.assess_research_inference_readiness(e)
    assert r['status']=='blocked' and 'protocol_digest_present' in r['failed_checks']

def test_governance_gate_marks_external_discrepancy_as_blocked():
    r=v.assess_research_inference_readiness(evidence(),external_reference_status='discrepant')
    assert r['status']=='blocked_external_discrepancy'

def test_governance_gate_rejects_unsupported_evidence_fields():
    import pytest
    e=evidence(); e['claim_rejuvenation']=True
    with pytest.raises(ValueError): v.assess_research_inference_readiness(e)
