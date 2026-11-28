import hashlib, pytest
from medusa.domain import synthesis_predictive_conditional_ctm_v459 as m
D=hashlib.sha256(b'ref').hexdigest()
def test_ctm_product_and_crossing():
 r=m.run_fixed_reference_ctm([.01,.02,.03],betting_fractions=.5,reference_digest=D,reference_size=100,provider_id='fixed-reference-provider-v1',conditional_superuniformity_attested=True,reference_frozen=True,alpha=.05)
 assert r['first_crossing_time'] is not None and len(r['log_e_process'])==3
def test_fixed_reference_and_attestation_required():
 with pytest.raises(ValueError): m.run_fixed_reference_ctm([.1],betting_fractions=.5,reference_digest=D,reference_size=100,provider_id='provider',conditional_superuniformity_attested=False,reference_frozen=True)
 with pytest.raises(ValueError): m.run_fixed_reference_ctm([.1],betting_fractions=.5,reference_digest='bad',reference_size=100,provider_id='provider-v1',conditional_superuniformity_attested=True,reference_frozen=True)
def test_predictable_fraction_and_no_zero_p_values():
 with pytest.raises(ValueError): m.run_fixed_reference_ctm([0],betting_fractions=.5,reference_digest=D,reference_size=100,provider_id='provider-v1',conditional_superuniformity_attested=True,reference_frozen=True)
 with pytest.raises(ValueError): m.run_fixed_reference_ctm([.1,.2],betting_fractions=[.5,1.1],reference_digest=D,reference_size=100,provider_id='provider-v1',conditional_superuniformity_attested=True,reference_frozen=True)
