"""MEDUSA V4.63 integrated sequential research review gate."""
from __future__ import annotations
from hashlib import sha256
import json, math
VERSION="4.63.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v463.integrated-sequential-research-gate.v1"
REQUIRED_COMMON=["protocol_preregistered","registry_hash_chain_verified","filtration_declared","all_event_orders_valid","methods_and_endpoints_declared","external_reference_status_declared","synthetic_data_only"]

def assess_sequential_research_gate(evidence:dict, *, external_reference_status:str="pending")->dict:
    if not isinstance(evidence,dict): raise ValueError("evidence must be object")
    allowed=set(REQUIRED_COMMON)|{"hypotheses_requested","hypotheses_registered","e_values_validity_attested","fdr_procedure","fdr_alpha","fdr_hypotheses","fdr_decisions","fdr_sup_adjuster","fdr_sup_common_filtration","raw_maxima_used_directly","fwer_procedure","fwer_alpha","fwer_budget_spent","fwer_graph_predeclared","fwer_pvalues_valid","shift_reference_frozen","shift_conditional_validity_attested","shift_reference_digest","aci_processed","aci_miscoverage_count","aci_long_run_bound_reported","missingness_provenance","mnar_delta_grid_predeclared","mnar_tipping_point_reported","unresolved_fit_failures","protocol_digest","notes"}
    extra=set(evidence)-allowed
    if extra: raise ValueError(f"unsupported evidence fields: {sorted(extra)}")
    checks={k:bool(evidence.get(k,False)) for k in REQUIRED_COMMON}
    hreq=int(evidence.get("hypotheses_requested",-1)); hreg=int(evidence.get("hypotheses_registered",-1)); checks["hypothesis_counts_consistent"]=hreq>0 and hreg==hreq
    checks["zero_unresolved_fit_failures"]=int(evidence.get("unresolved_fit_failures",-1))==0
    digest=str(evidence.get("protocol_digest","")); checks["protocol_digest_valid"]=len(digest)==64 and all(c in '0123456789abcdef' for c in digest.lower())
    methods=[]
    fdr=evidence.get("fdr_procedure")
    if fdr:
        a=float(evidence.get("fdr_alpha",0)); n=int(evidence.get("fdr_hypotheses",0)); d=int(evidence.get("fdr_decisions",-1))
        checks["fdr_e_value_provenance"]=evidence.get("e_values_validity_attested") is True
        checks["fdr_counts_and_alpha"]=0<a<1 and n>0 and 0<=d<=n
        if fdr not in {"e-LOND","Ue-LOND"}: checks["fdr_procedure_registered"]=False
        else: checks["fdr_procedure_registered"]=True
        methods.append("online_fdr")
    if evidence.get("fdr_sup_adjuster") or evidence.get("raw_maxima_used_directly") is True:
        checks["fdr_sup_adjusted"]=evidence.get("fdr_sup_adjuster")=="sqrt_minus_one" and evidence.get("fdr_sup_common_filtration") is True and evidence.get("raw_maxima_used_directly") is False
        methods.append("fdr_sup")
    if evidence.get("fwer_procedure"):
        a=float(evidence.get("fwer_alpha",0)); spent=float(evidence.get("fwer_budget_spent",math.inf))
        checks["fwer_budget_valid"]=0<a<1 and 0<=spent<=a+1e-12
        checks["fwer_graph_and_pvalues_valid"]=evidence.get("fwer_graph_predeclared") is True and evidence.get("fwer_pvalues_valid") is True
        methods.append("online_fwer")
    if evidence.get("shift_reference_digest"):
        rd=str(evidence.get("shift_reference_digest","")); checks["shift_reference_valid"]=len(rd)==64 and all(c in '0123456789abcdef' for c in rd.lower()) and evidence.get("shift_reference_frozen") is True and evidence.get("shift_conditional_validity_attested") is True
        methods.append("shift_detection")
    if "aci_processed" in evidence:
        n=int(evidence.get("aci_processed",-1)); m=int(evidence.get("aci_miscoverage_count",-1))
        checks["aci_accounting_valid"]=n>0 and 0<=m<=n and evidence.get("aci_long_run_bound_reported") is True
        methods.append("adaptive_conformal")
    if evidence.get("missingness_provenance"):
        checks["mnar_sensitivity_reported"]=evidence.get("mnar_delta_grid_predeclared") is True and evidence.get("mnar_tipping_point_reported") is True
        methods.append("missingness_sensitivity")
    if external_reference_status not in {"pending","matched","discrepant","not_applicable"}: raise ValueError("invalid external_reference_status")
    failed=[k for k,v in checks.items() if not v]
    if failed or external_reference_status=="discrepant": status="blocked"
    elif external_reference_status=="pending": status="research_review_ready_external_replication_pending"
    else: status="research_review_ready"
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,"status":status,"checks":checks,"failed_checks":failed,"methods_in_scope":methods,"external_reference_status":external_reference_status,"clinical_use_authorized":False,"production_pooling_authorized":False,"synthetic_only":True,"next_action":"independent statistical review; confirm each method's assumptions and external reference concordance before broader research use","evidence_digest":sha256(json.dumps(evidence,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()}
