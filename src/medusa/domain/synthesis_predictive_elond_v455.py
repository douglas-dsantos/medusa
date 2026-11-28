"""MEDUSA V4.55: e-LOND online FDR under arbitrary dependence.

The deterministic e-LOND threshold follows Xu & Ramdas (AISTATS 2024):
alpha_t = q * gamma_t * (R_{t-1}+1), with sum gamma_t <= 1, and reject when
E_t >= 1/alpha_t. The guarantee is valid for a stream of valid e-values under
arbitrary dependence across hypotheses. Clipping alpha_t at 1 is conservative.
"""
from __future__ import annotations
import math
from typing import Any
VERSION="4.55.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v455.online-elond.v1"

def default_discount_weights(n:int)->list[float]:
    if isinstance(n,bool) or not isinstance(n,int) or n<1: raise ValueError("n must be a positive integer")
    return [1.0/(t*(t+1)) for t in range(1,n+1)]

def calibrate_p_to_e(p_value:float, *, alpha:float, gamma_t:float, time_index:int)->float:
    """Xu-Ramdas r-LOND calibrator (Corollary 1), for valid superuniform p-values."""
    p=float(p_value); a=float(alpha); g=float(gamma_t)
    if not 0<=p<=1 or not 0<a<1 or not 0<g<=1 or isinstance(time_index,bool) or time_index<1: raise ValueError("invalid calibrator inputs")
    harmonic=sum(1.0/i for i in range(1,time_index+1))
    denom=a*g*math.ceil(max(p*harmonic/(a*g),1.0))
    return 1.0/denom

def e_lond_online_fdr(e_values:Any, *, alpha:float=0.05, gamma_weights:Any|None=None, uniforms:Any|None=None)->dict[str,Any]:
    vals=[float(x) for x in e_values]
    if not vals or any(not math.isfinite(x) or x<0 for x in vals): raise ValueError("e_values must be a nonempty finite nonnegative sequence")
    a=float(alpha)
    if not 0<a<1: raise ValueError("alpha must be in (0,1)")
    weights=default_discount_weights(len(vals)) if gamma_weights is None else [float(x) for x in gamma_weights]
    if len(weights)!=len(vals) or any(not math.isfinite(x) or x<0 for x in weights) or sum(weights)>1+1e-12: raise ValueError("gamma_weights must match stream and sum to at most one")
    if uniforms is not None:
        us=[float(x) for x in uniforms]
        if len(us)!=len(vals) or any(not math.isfinite(u) or not 0<u<=1 for u in us): raise ValueError("uniforms must be independent externally generated values in (0,1]")
    else: us=[1.0]*len(vals)
    discoveries=[]; rows=[]; r=0
    for i,(e,g,u) in enumerate(zip(vals,weights,us),start=1):
        level=min(1.0,a*g*(r+1)/u)
        threshold=(1.0/level) if level>0 else math.inf
        reject=e>=threshold
        if reject: r+=1; discoveries.append(i)
        rows.append({"t":i,"e_value":e,"gamma":g,"uniform":u,"test_level":level,"e_threshold":threshold,"rejected":reject,"discoveries_so_far":r})
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,"method":"Ue-LOND" if uniforms is not None else "e-LOND","alpha":a,"gamma_sum":sum(weights),"number_of_hypotheses":len(vals),"discoveries":discoveries,"rows":rows,"guarantee":"FDR(R_t) <= alpha for every t under valid e-values and arbitrary cross-hypothesis dependence; randomized variant additionally requires uniforms independent of the e-values and past","assumptions":["each supplied value is a valid e-value for its null","hypotheses arrive in declared order","gamma sequence is fixed in advance and sums to at most one","optional uniforms are independent and generated before the associated decision"],"synthetic_only":True,"clinical_use_authorized":False,"production_pooling_authorized":False}
