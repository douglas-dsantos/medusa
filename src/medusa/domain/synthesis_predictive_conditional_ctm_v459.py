"""MEDUSA V4.59: fixed-reference conditional conformal test martingale adapter.

The module consumes conditional superuniform p-values produced by a separate,
validated fixed-reference conformal provider. It does not derive those p-values
from raw reference scores because ordinary empirical ranks are not automatically
superuniform conditional on a fixed finite reference sample.
"""
from __future__ import annotations
from hashlib import sha256
import math, json
import numpy as np
VERSION="4.59.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v459.fixed-reference-conditional-ctm.v1"

def run_fixed_reference_ctm(p_values, *, betting_fractions, reference_digest:str, reference_size:int,
                             provider_id:str, conditional_superuniformity_attested:bool,
                             reference_frozen:bool, alpha:float=.05)->dict:
    p=np.asarray(p_values,float); lam=np.asarray(betting_fractions,float)
    if p.ndim!=1 or p.size<1 or np.any(~np.isfinite(p)) or np.any((p<=0)|(p>1)): raise ValueError("p_values must lie in (0,1]")
    if lam.ndim==0: lam=np.full(p.size,float(lam))
    if lam.shape!=p.shape or np.any(~np.isfinite(lam)) or np.any((lam<=0)|(lam>1)): raise ValueError("predictable betting fractions must be in (0,1]")
    digest=str(reference_digest).lower()
    if len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest): raise ValueError("reference_digest must be a SHA-256 digest")
    if isinstance(reference_size,bool) or not isinstance(reference_size,int) or reference_size<20: raise ValueError("reference_size must be at least 20")
    if len(str(provider_id).strip())<5 or conditional_superuniformity_attested is not True or reference_frozen is not True:
        raise ValueError("a fixed-reference provider and conditional superuniformity attestation are required")
    a=float(alpha)
    if not 0<a<1: raise ValueError("alpha must be in (0,1)")
    log_factors=np.log(lam)+(lam-1.0)*np.log(p)
    log_e=np.cumsum(log_factors)
    log_max=np.maximum.accumulate(np.concatenate([[0.0],log_e]))[1:]
    crossing=np.flatnonzero(log_max>=-math.log(a))
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,"method":"fixed-reference conditional conformal test martingale","reference_digest":digest,"reference_size":reference_size,"provider_id":provider_id,"reference_frozen":True,"conditional_superuniformity_attested":True,"betting_fractions_predictable":True,"p_values":p.tolist(),"log_e_process":log_e.tolist(),"log_running_max":log_max.tolist(),"first_crossing_time":int(crossing[0]+1) if crossing.size else None,"anytime_p_terminal":min(1.0,math.exp(-float(log_max[-1]))) if log_max[-1]<745 else 0.0,"alpha":a,"guarantee":"Ville-valid conditional on the fixed reference and past only if provider p-values are conditionally superuniform and lambda_t is predictable in (0,1]","implementation_boundary":"MEDUSA consumes validated conditional p-values; it does not reproduce the finite-reference correction of Shaer et al. 2026","synthetic_only":True,"clinical_use_authorized":False,"production_pooling_authorized":False}
