"""MEDUSA V4.57: predeclared graphical alpha-recycling for online FWER.

This is a transparent finite-family graphical Bonferroni procedure. It is
related to, but is NOT a reimplementation of, ADDIS-Graphs. It requires valid
marginal p-values, a finite preregistered family, fixed order, initial alpha
weights with total <= alpha, and a preregistered transition matrix.
"""
from __future__ import annotations
import math
import numpy as np
VERSION="4.57.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v457.graphical-online-fwer.v1"

def run_graphical_online_fwer(p_values, *, alpha:float, initial_weights, transition_matrix, hypothesis_ids=None, predeclared:bool=False)->dict:
    p=np.asarray(p_values,dtype=float); w=np.asarray(initial_weights,dtype=float); G=np.asarray(transition_matrix,dtype=float)
    if p.ndim!=1 or p.size==0 or np.any(~np.isfinite(p)) or np.any((p<0)|(p>1)): raise ValueError("p_values must be a nonempty vector in [0,1]")
    k=p.size; a=float(alpha)
    if not 0<a<1 or predeclared is not True: raise ValueError("alpha and preregistration are required")
    if w.shape!=(k,) or np.any(~np.isfinite(w)) or np.any(w<0) or float(w.sum())>1+1e-12: raise ValueError("initial_weights must be nonnegative and sum to at most one")
    if G.shape!=(k,k) or np.any(~np.isfinite(G)) or np.any(G<0) or np.any(G.sum(axis=1)>1+1e-12): raise ValueError("transition_matrix must be nonnegative with row sums <=1")
    if np.any(np.diag(G)>1e-12): raise ValueError("self-transition edges are not allowed")
    ids=[str(x) for x in hypothesis_ids] if hypothesis_ids is not None else [f"H{i+1}" for i in range(k)]
    if len(ids)!=k or len(set(ids))!=k: raise ValueError("hypothesis_ids must be unique and match p_values")
    local=a*w.copy(); rejected=[]; rows=[]
    for i in range(k):
        level=float(min(1.0,local[i])); reject=bool(p[i]<=level)
        row={"order":i+1,"hypothesis_id":ids[i],"p_value":float(p[i]),"local_alpha":level,"rejected":reject,"alpha_before":float(local.sum())}
        if reject:
            rejected.append(ids[i]); transfer=float(local[i]); local[i]=0.0
            for j in range(i+1,k): local[j]+=transfer*G[i,j]
            row["recycled_alpha"] = transfer
        else:
            row["recycled_alpha"] = 0.0
        row["alpha_after"] = float(local.sum())
        if row["alpha_after"]>a+1e-10: raise RuntimeError("alpha budget exceeded")
        rows.append(row)
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,"method":"fixed-family graphical alpha recycling with weighted Bonferroni local tests","alpha":a,"hypothesis_ids":ids,"rejections":rejected,"rows":rows,"remaining_alpha":float(local.sum()),"strong_fwer_bound":a,"dependence_requirement":"arbitrary dependence allowed when each marginal p-value is valid under its null","limitations":"finite family and fixed hypothesis order only; not ADDIS-Graphs; no data-adaptive graph redesign; invalid p-values invalidate the guarantee","synthetic_only":True,"clinical_use_authorized":False,"production_pooling_authorized":False}
