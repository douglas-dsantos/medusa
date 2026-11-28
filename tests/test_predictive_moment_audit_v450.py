import numpy as np, pytest
from medusa.domain import synthesis_predictive_moment_audit_v450 as v

def test_analytic_normal_envelope_passes_with_safety_factor():
    r=v.normal_variance_envelope(np.linspace(.5,1.5,50),safety_factor=1.1,source='analytic normal variance from predeclared scale design',predeclared=True)
    assert r['envelope_passed_on_supplied_truth'] and r['violation_count']==0

def test_envelope_audit_detects_underbound_and_reports_indices():
    r=v.audit_moment_envelope([1,2,3],[1.1,1.5,3.1],moment_order=2,bound_source='external analytic moment derivation',predeclared=True)
    assert r['violating_time_indices_zero_based']==[1]

def test_envelope_audit_rejects_missing_provenance_and_invalid_moment():
    with pytest.raises(ValueError): v.audit_moment_envelope([1],[1],moment_order=2,bound_source='x',predeclared=True)
    with pytest.raises(ValueError): v.audit_moment_envelope([1],[1],moment_order=1,bound_source='analytic source',predeclared=True)
