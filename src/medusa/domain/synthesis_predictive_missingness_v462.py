"""MEDUSA V4.62: two-stage response diagnostics, IPW and MNAR delta sensitivity.

The module is a research helper using supplied response propensities. It does
not fit a propensity model or establish MAR. Two-stage IPW requires sequential
conditional-MAR, positivity, and correctly specified response probabilities.
MNAR delta analysis is sensitivity analysis, not identification from observed
records.
"""
from __future__ import annotations
import math
import numpy as np
VERSION="4.62.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v462.missingness-mnar-sensitivity.v1"

def _smd(a,b):
    a=np.asarray(a,float); b=np.asarray(b,float)
    if a.size<2 or b.size<2: return None
    va=float(np.var(a,ddof=1)); vb=float(np.var(b,ddof=1)); pooled=math.sqrt(max(0,(va+vb)/2))
    if pooled==0: return 0.0 if float(np.mean(a))==float(np.mean(b)) else None
    return float((np.mean(a)-np.mean(b))/pooled)

def response_diagnostics(covariates, baseline_response, followup_response)->dict:
    X=np.asarray(covariates,float); b=np.asarray(baseline_response,bool); f=np.asarray(followup_response,bool)
    if X.ndim!=2 or X.shape[0]!=b.size or f.size!=b.size or np.any(~np.isfinite(X)): raise ValueError("covariates and response indicators must align")
    if np.any(f & ~b): raise ValueError("followup response cannot be true when baseline response is false")
    never=~b; drop=b & ~f; retained=b & f
    rows=[]
    for j in range(X.shape[1]):
        rows.append({"covariate_index":j,"smd_never_responders_vs_baseline_responders":_smd(X[never,j],X[b,j]),"smd_dropout_vs_followup_completers":_smd(X[drop,j],X[retained,j])})
    return {"schema":SCHEMA,"application_version":VERSION,"baseline_responders":int(b.sum()),"never_responders":int(never.sum()),"dropouts_among_baseline_responders":int(drop.sum()),"followup_completers":int(retained.sum()),"covariate_balance":rows,"interpretation":"descriptive standardized mean differences; not tests of missingness mechanism","synthetic_only":True}

def two_stage_ipw_mean(outcomes, observed, p_baseline, p_followup, *, truncation_quantiles=(.01,.99))->dict:
    y=np.asarray(outcomes,float); o=np.asarray(observed,bool); pb=np.asarray(p_baseline,float); pf=np.asarray(p_followup,float)
    if y.ndim!=1 or o.shape!=y.shape or pb.shape!=y.shape or pf.shape!=y.shape: raise ValueError("all vectors must have same one-dimensional shape")
    if np.any(~np.isfinite(pb)) or np.any(~np.isfinite(pf)) or np.any((pb<=0)|(pb>1)) or np.any((pf<=0)|(pf>1)): raise ValueError("response propensities must be in (0,1]")
    if np.any(~np.isfinite(y[o])) or o.sum()<2: raise ValueError("at least two observed finite outcomes required")
    q0,q1=map(float,truncation_quantiles)
    if not 0<=q0<q1<=1: raise ValueError("invalid truncation quantiles")
    raw=1/(pb[o]*pf[o]); lo,hi=np.quantile(raw,[q0,q1]); weights=np.clip(raw,lo,hi)
    est=float(np.sum(weights*y[o])/np.sum(weights)); ess=float(weights.sum()**2/np.sum(weights**2))
    return {"estimate":est,"observed_n":int(o.sum()),"cohort_n":int(y.size),"raw_weight_min":float(raw.min()),"raw_weight_max":float(raw.max()),"truncation_bounds":[float(lo),float(hi)],"effective_sample_size":ess,"weight_sum":float(weights.sum()),"assumptions":["sequential conditional missing at random at each response stage","positivity of both response probabilities","response propensity models correctly specified or externally valid","target population and observation process correctly defined"],"limitations":"propensities are supplied, not estimated; no standard error is calculated; IPW does not eliminate residual MNAR bias"}

def delta_adjustment(*, observed_mean:float, predicted_missing_mean:float, missing_fraction:float, delta:float)->float:
    vals=[float(observed_mean),float(predicted_missing_mean),float(missing_fraction),float(delta)]
    if any(not math.isfinite(x) for x in vals) or not 0<=vals[2]<=1: raise ValueError("invalid delta adjustment inputs")
    return (1-vals[2])*vals[0]+vals[2]*(vals[1]+vals[3])

def tipping_point_delta(*, observed_mean:float, predicted_missing_mean:float, missing_fraction:float, delta_grid, decision_threshold:float=0.0, direction:str="above")->dict:
    grid=[float(x) for x in delta_grid]
    if not grid or any(not math.isfinite(x) for x in grid) or grid!=sorted(set(grid)): raise ValueError("delta_grid must be strictly increasing finite values")
    if direction not in {"above","below"}: raise ValueError("direction must be above or below")
    estimates=[delta_adjustment(observed_mean=observed_mean,predicted_missing_mean=predicted_missing_mean,missing_fraction=missing_fraction,delta=d) for d in grid]
    baseline=estimates[0]; sign0=baseline>=decision_threshold if direction=="above" else baseline<=decision_threshold
    idx=next((i for i,e in enumerate(estimates) if (e>=decision_threshold if direction=="above" else e<=decision_threshold)!=sign0),None)
    return {"delta_grid":grid,"adjusted_estimates":estimates,"decision_threshold":float(decision_threshold),"direction":direction,"tipping_point_delta":grid[idx] if idx is not None else None,"tipping_point_found_within_grid":idx is not None,"classification":"sensitivity result only; delta assumptions are not identified from observed data"}
