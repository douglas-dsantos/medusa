"""MEDUSA V4.56: FDR-sup using adjusted running maxima of e-processes.

Naive e-BH on running maxima is invalid for arbitrary dependence. This module
uses the admissible adjuster A(x)=sqrt(x)-1 (x>=1), for which
integral_1^inf A(x)/x^2 dx = 1. Adjusted maxima are e-processes; e-BH is then
applied across a common filtration.
"""
from __future__ import annotations
import math
import numpy as np
VERSION="4.56.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v456.fdr-sup-adjusted-maxima.v1"

def sqrt_minus_one_adjuster(x:float)->float:
    x=float(x)
    if not math.isfinite(x) or x<1: raise ValueError("adjuster domain is [1, infinity)")
    return math.sqrt(x)-1.0

def _e_bh(values:dict[str,float],alpha:float)->list[str]:
    items=sorted(values.items(),key=lambda kv:(-kv[1],kv[0])); k=len(items); kstar=0
    for rank,(_,e) in enumerate(items,start=1):
        if e>=k/(alpha*rank): kstar=rank
    return [name for name,_ in items[:kstar]]

def adjusted_maximum_e_bh(e_processes:dict[str,list[float]], *, alpha:float=0.05, common_filtration_id:str, adjuster:str="sqrt_minus_one")->dict:
    if not isinstance(e_processes,dict) or len(e_processes)<2: raise ValueError("at least two e-processes are required")
    if not isinstance(common_filtration_id,str) or len(common_filtration_id.strip())<4: raise ValueError("common filtration identifier is required")
    if not 0<float(alpha)<1: raise ValueError("alpha must be in (0,1)")
    if adjuster!="sqrt_minus_one": raise ValueError("unsupported adjuster")
    arrays={}
    for k,seq in e_processes.items():
        x=np.asarray(seq,dtype=float)
        if x.ndim!=1 or x.size<1 or np.any(~np.isfinite(x)) or np.any(x<0): raise ValueError("each e-process must be a finite nonnegative vector")
        if not math.isclose(float(x[0]),1.0,rel_tol=0,abs_tol=1e-12): raise ValueError("each e-process must start at one")
        arrays[str(k)]=x
    lengths={len(x) for x in arrays.values()}
    if len(lengths)!=1: raise ValueError("all e-processes must share the same time grid")
    n=lengths.pop(); maxima={k:np.maximum.accumulate(x) for k,x in arrays.items()}
    adjusted={k:np.sqrt(v)-1.0 for k,v in maxima.items()}
    rows=[]; prior=set()
    for t in range(n):
        current={k:float(v[t]) for k,v in adjusted.items()}
        rejected=set(_e_bh(current,float(alpha)))
        if not prior.issubset(rejected): raise RuntimeError("carefree rejection monotonicity failed")
        rows.append({"t":t,"adjusted_e_values":current,"rejected":sorted(rejected),"new_rejections":sorted(rejected-prior)})
        prior=rejected
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,"method":"adjusted-running-maximum-eBH","alpha":float(alpha),"adjuster":adjuster,"common_filtration_id":common_filtration_id,"number_of_hypotheses":len(arrays),"rows":rows,"final_rejections":sorted(prior),"fdr_sup_bound":float(alpha),"guarantee":"FDR-sup <= alpha under arbitrary cross-process dependence when each input is a valid e-process adapted to the same common filtration","raw_running_maxima_used_directly":False,"synthetic_only":True,"clinical_use_authorized":False,"production_pooling_authorized":False}

def naive_running_max_e_bh_is_valid(*, arbitrary_dependence:bool=True)->dict:
    return {"method":"naive-eBH-on-running-maxima","inference_authorized":False,"valid_under_arbitrary_dependence":False,"reason":"running maxima of e-processes are not themselves e-processes; naive e-BH can fail FDR-sup control under arbitrary dependence","diagnostic_only":True}
