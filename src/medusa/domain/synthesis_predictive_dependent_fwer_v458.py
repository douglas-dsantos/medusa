"""MEDUSA V4.58: online FWER under dependent test streams.

Two tracks are kept separate: (A) finite-sample e-process alpha spending,
valid under arbitrary dependence by Ville + union bound; (B) asymptotic z-test
spending, valid only to the extent that the marginal asymptotic p-values are
superuniform. The latter is a benchmark/approximation, not a reproduction of
the Jankovic-Fischer-Brannath 2026 procedure.
"""
from __future__ import annotations
import math
import numpy as np
from scipy.stats import norm
VERSION="4.58.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v458.dependent-online-fwer.v1"

def _weights(n,weights):
    w=np.asarray(weights if weights is not None else [1/(i*(i+1)) for i in range(1,n+1)],float)
    if w.shape!=(n,) or np.any(~np.isfinite(w)) or np.any(w<0) or w.sum()>1+1e-12: raise ValueError("weights must match stream and sum to <=1")
    return w

def fwer_from_e_processes(processes:dict[str,list[float]], *, alpha:float=.05, weights=None)->dict:
    if not isinstance(processes,dict) or not processes: raise ValueError("processes are required")
    keys=list(processes); arrays={k:np.asarray(v,float) for k,v in processes.items()}; n=len(keys)
    if any(x.ndim!=1 or x.size<1 or np.any(~np.isfinite(x)) or np.any(x<0) or not math.isclose(x[0],1,abs_tol=1e-12) for x in arrays.values()): raise ValueError("each valid e-process must be finite, nonnegative and start at one")
    if len({len(x) for x in arrays.values()})!=1: raise ValueError("all processes must have the same horizon")
    a=float(alpha); w=_weights(n,weights)
    if not 0<a<1: raise ValueError("alpha must be in (0,1)")
    rows=[]
    for key,weight in zip(keys,w):
        m=np.maximum.accumulate(arrays[key]); threshold=1/(a*weight) if weight>0 else math.inf
        crossing=np.flatnonzero(m>=threshold)
        rows.append({"hypothesis_id":key,"alpha_allocation":float(a*weight),"threshold":threshold,"first_crossing_time":int(crossing[0]) if crossing.size else None,"rejected":bool(crossing.size)})
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,"track":"finite_sample_e_process_spending","alpha":a,"allocation_sum":float(w.sum()),"hypotheses":rows,"fwer_bound":a,"guarantee":"strong FWER <= alpha by Ville's inequality per valid e-process and union bound; arbitrary cross-process dependence allowed","synthetic_only":True,"clinical_use_authorized":False,"production_pooling_authorized":False}

def asymptotic_online_fwer_from_z(z_statistics, *, alpha:float=.05, weights=None)->dict:
    z=np.asarray(z_statistics,float)
    if z.ndim!=1 or z.size<1 or np.any(~np.isfinite(z)): raise ValueError("z_statistics must be finite vector")
    a=float(alpha); w=_weights(z.size,weights)
    if not 0<a<1: raise ValueError("alpha must be in (0,1)")
    p=np.minimum(1.0,2.0*norm.sf(np.abs(z)))
    rows=[]
    for i,(zi,pi,wi) in enumerate(zip(z,p,w),start=1):
        level=a*wi; rows.append({"hypothesis_index":i,"z":float(zi),"asymptotic_p_value":float(pi),"alpha_spending":float(level),"rejected":bool(pi<=level)})
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,"track":"asymptotic_marginal_pvalue_spending","alpha":a,"rows":rows,"fwer_claim":"asymptotic only: alpha spending controls FWER if each asymptotic p-value is marginally superuniform in the limit; no finite-sample guarantee is asserted","reference_method_reproduced":False,"reference":"Jankovic, Fischer & Brannath (2026), asymptotic online FWER under dependent test statistics","synthetic_only":True,"clinical_use_authorized":False,"production_pooling_authorized":False}

def simulate_correlated_null_z(*, n_simulations:int=1000, n_hypotheses:int=5, correlation:float=.5, alpha:float=.05, seed:int=20261108)->dict:
    if n_simulations<100 or n_hypotheses<2 or not -1/(n_hypotheses-1)<correlation<1: raise ValueError("invalid simulation dimensions/correlation")
    corr=np.full((n_hypotheses,n_hypotheses),float(correlation)); np.fill_diagonal(corr,1)
    eig=np.linalg.eigvalsh(corr)
    if eig.min()<=0: raise ValueError("correlation matrix must be positive definite")
    rng=np.random.default_rng(seed); z=rng.multivariate_normal(np.zeros(n_hypotheses),corr,size=n_simulations)
    w=np.asarray([1/(i*(i+1)) for i in range(1,n_hypotheses+1)])
    p=2*norm.sf(np.abs(z)); reject=p<=alpha*w
    fwer=reject.any(axis=1); rate=float(fwer.mean()); se=math.sqrt(rate*(1-rate)/n_simulations)
    return {"n_simulations":n_simulations,"n_hypotheses":n_hypotheses,"correlation":correlation,"empirical_fwer":rate,"mcse":se,"interpretation":"synthetic diagnostic only; asymptotic marginal z calibration and finite Monte Carlo uncertainty remain separate from the theorem"}
