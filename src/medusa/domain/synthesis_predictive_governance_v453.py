"""V4.53 governance gate for research-only sequential inference reports."""
from __future__ import annotations
from hashlib import sha256
import json
VERSION='4.53.0'; METHOD_VERSION='1.0.0'; SCHEMA='medusa.v453.sequential-inference-governance.v1'
REQUIRED=['campaign_complete','all_requested_replications_accounted','zero_unresolved_fit_failures','moment_bounds_predeclared','moment_bounds_have_provenance','conditional_moment_assumption_attested','common_mean_attested','multiplicity_accounted','no_posthoc_bound_or_schedule_selection','checkpoint_integrity_verified']

def assess_research_inference_readiness(evidence:dict,*,external_reference_status:str='pending')->dict:
    if not isinstance(evidence,dict): raise ValueError('evidence must be an object')
    allowed=set(REQUIRED)|{'completed_replications','valid_replications','fit_failures','requested_replications','endpoint_count','familywise_alpha','protocol_digest','notes'}
    extra=set(evidence)-allowed
    if extra: raise ValueError(f'unsupported evidence fields: {sorted(extra)}')
    checks={k:bool(evidence.get(k,False)) for k in REQUIRED}
    requested=int(evidence.get('requested_replications',-1)); completed=int(evidence.get('completed_replications',-1)); valid=int(evidence.get('valid_replications',-1)); failures=int(evidence.get('fit_failures',-1))
    counts_ok=requested>0 and completed==requested and valid==completed and failures==0
    checks['replication_counts_consistent']=counts_ok
    # Numeric ledger fields override optimistic booleans; contradictory failure counts block readiness.
    checks['campaign_complete']=bool(checks['campaign_complete'] and requested>0 and completed==requested)
    checks['all_requested_replications_accounted']=bool(checks['all_requested_replications_accounted'] and requested>0 and completed==requested and valid+failures==completed)
    checks['zero_unresolved_fit_failures']=bool(checks['zero_unresolved_fit_failures'] and failures==0)
    endpoint_count=int(evidence.get('endpoint_count',0)); alpha=float(evidence.get('familywise_alpha',0))
    checks['endpoint_family_declared']=endpoint_count>0 and 0<alpha<1
    digest=str(evidence.get('protocol_digest',''))
    checks['protocol_digest_present']=len(digest)==64 and all(c in '0123456789abcdef' for c in digest.lower())
    if external_reference_status not in {'pending','matched','discrepant','not_applicable'}: raise ValueError('invalid external_reference_status')
    failed=[k for k,v in checks.items() if not v]
    if failed: status='blocked'
    elif external_reference_status=='discrepant': status='blocked_external_discrepancy'
    elif external_reference_status=='pending': status='research_review_ready_external_replication_pending'
    else: status='research_review_ready'
    payload={'schema':SCHEMA,'application_version':VERSION,'method_version':METHOD_VERSION,'status':status,'checks':checks,'failed_checks':failed,'external_reference_status':external_reference_status,'clinical_use_authorized':False,'production_pooling_authorized':False,'next_action':'independent scientific review; external validation remains required when method has an external reference','evidence_digest':sha256(json.dumps(evidence,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'synthetic_only':True}
    return payload
