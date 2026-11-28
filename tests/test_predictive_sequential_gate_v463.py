import hashlib, pytest
from medusa.domain import synthesis_predictive_sequential_gate_v463 as m
D=lambda s:hashlib.sha256(s.encode()).hexdigest()
def evidence():
 return {k:True for k in m.REQUIRED_COMMON}|{'hypotheses_requested':4,'hypotheses_registered':4,'unresolved_fit_failures':0,'protocol_digest':D('protocol'),'fdr_procedure':'e-LOND','fdr_alpha':.05,'fdr_hypotheses':4,'fdr_decisions':1,'e_values_validity_attested':True,'fwer_procedure':'graphical_online_fwer','fwer_alpha':.05,'fwer_budget_spent':.04,'fwer_graph_predeclared':True,'fwer_pvalues_valid':True,'shift_reference_digest':D('reference'),'shift_reference_frozen':True,'shift_conditional_validity_attested':True,'aci_processed':100,'aci_miscoverage_count':9,'aci_long_run_bound_reported':True,'missingness_provenance':'synthetic response propensities','mnar_delta_grid_predeclared':True,'mnar_tipping_point_reported':True}
def test_integrated_gate_ready_pending_external_review():
 r=m.assess_sequential_research_gate(evidence()); assert r['status']=='research_review_ready_external_replication_pending' and not r['clinical_use_authorized']
def test_contradictory_counts_and_failure_block_even_if_booleans_true():
 e=evidence(); e['hypotheses_registered']=3; e['unresolved_fit_failures']=1; r=m.assess_sequential_research_gate(e); assert r['status']=='blocked'
def test_raw_maxima_without_adjuster_and_fwer_budget_overrun_block():
 e=evidence(); e['raw_maxima_used_directly']=True; e['fwer_budget_spent']=.06; r=m.assess_sequential_research_gate(e); assert r['status']=='blocked' and 'fdr_sup_adjusted' in r['failed_checks']
def test_unknown_evidence_fields_rejected():
 e=evidence(); e['clinical_decision']=True
 with pytest.raises(ValueError): m.assess_sequential_research_gate(e)
