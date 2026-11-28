"""MEDUSA V4.61: Adaptive Conformal Inference long-run coverage controller.

This is a transparent ACI alpha-update implementation. The deterministic
long-run miscoverage inequality follows by telescoping the update. It is not a
per-time conditional coverage guarantee and can oscillate under changing data.
"""
from __future__ import annotations
import math
import numpy as np
VERSION="4.61.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v461.adaptive-conformal-inference.v1"

def run_aci(nonconformity_scores, calibration_scores, *, target_miscoverage:float=.1, initial_alpha:float|None=None, gamma:float=.01)->dict:
    test=np.asarray(nonconformity_scores,float); cal=np.asarray(calibration_scores,float)
    if test.ndim!=1 or test.size<1 or np.any(~np.isfinite(test)): raise ValueError("nonconformity_scores must be finite nonempty vector")
    if cal.ndim!=1 or cal.size<10 or np.any(~np.isfinite(cal)): raise ValueError("calibration_scores must be finite with at least 10 values")
    target=float(target_miscoverage); start=target if initial_alpha is None else float(initial_alpha); step=float(gamma)
    if not 0<target<1 or not 0<start<1 or not math.isfinite(step) or step<=0: raise ValueError("invalid ACI parameters")
    a_t=start; rows=[]; miss=0; stopped=False
    for t,score in enumerate(test,start=1):
        if not 0<a_t<1:
            stopped=True; break
        q=float(np.quantile(cal,1-a_t,method='higher'))
        error=int(score>q); miss+=error
        next_a=a_t+step*(target-error)
        rows.append({"t":t,"alpha_t":a_t,"threshold":q,"score":float(score),"miscovered":bool(error),"alpha_next":next_a})
        a_t=next_a
        if not 0<a_t<1:
            stopped=True; break
    n=len(rows)
    if n==0: raise ValueError("ACI left admissible alpha range before producing a prediction")
    bound=max(0.0,min(1.0,target+(start-a_t)/(step*n)))
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,"method":"adaptive conformal inference alpha update","target_miscoverage":target,"initial_alpha":start,"gamma":step,"processed":n,"requested":int(test.size),"miscoverage_count":miss,"empirical_miscoverage":miss/n,"pathwise_long_run_miscoverage_upper_bound":bound,"alpha_terminal":a_t,"stopped_at_alpha_boundary":stopped,"rows":rows,"guarantee_scope":"telescoping long-run miscoverage inequality for the processed sequence: mean error <= target + (alpha_1-alpha_(T+1))/(gamma*T); not per-time conditional coverage","limitations":"requires the specified ACI update to be followed; if alpha exits (0,1), processing stops; coverage may oscillate and no conditional or subgroup guarantee is implied","synthetic_only":True,"clinical_use_authorized":False,"production_pooling_authorized":False}
