"""MEDUSA V4.60: synthetic shift detector evaluation metrics."""
from __future__ import annotations
import math
import numpy as np
from medusa.domain import synthesis_predictive_conditional_ctm_v459 as ctm
VERSION="4.60.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v460.shift-detection-evaluation.v1"

def _crossing(p,lam,alpha):
 r=ctm.run_fixed_reference_ctm(p,betting_fractions=lam,reference_digest='a'*64,reference_size=100,provider_id='synthetic-validity-fixture-v1',conditional_superuniformity_attested=True,reference_frozen=True,alpha=alpha)
 return r['first_crossing_time']

def evaluate_shift_streams(null_streams, shifted_streams, *, change_time:int, alpha:float=.05, betting_fraction:float=.5)->dict:
    if not null_streams or not shifted_streams: raise ValueError("both null and shifted streams are required")
    nlen={len(x) for x in null_streams+shifted_streams}
    if len(nlen)!=1: raise ValueError("all streams must have equal horizon")
    horizon=nlen.pop()
    if isinstance(change_time,bool) or not isinstance(change_time,int) or not 1<=change_time<=horizon: raise ValueError("change_time must be inside horizon")
    if not 0<float(alpha)<1 or not 0<float(betting_fraction)<=1: raise ValueError("invalid alpha or betting fraction")
    null_hits=[_crossing(x,betting_fraction,alpha) for x in null_streams]
    alt_hits=[_crossing(x,betting_fraction,alpha) for x in shifted_streams]
    fa=sum(t is not None for t in null_hits)/len(null_hits)
    detected=[t for t in alt_hits if t is not None and t>=change_time]
    pre=[t for t in alt_hits if t is not None and t<change_time]
    delays=[t-change_time+1 for t in detected]
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,"horizon":horizon,"change_time":change_time,"null_streams":len(null_hits),"shifted_streams":len(alt_hits),"empirical_false_alarm_probability":fa,"empirical_detection_probability_after_change":len(detected)/len(alt_hits),"pre_change_alarm_count":len(pre),"median_detection_delay_conditional_on_detection":float(np.median(delays)) if delays else None,"mean_detection_delay_conditional_on_detection":float(np.mean(delays)) if delays else None,"right_censored_count":sum(t is None for t in alt_hits),"interpretation":"synthetic empirical metrics; false-alarm and delay estimates have Monte Carlo uncertainty and do not prove validity of upstream conformal p-values","synthetic_only":True,"clinical_use_authorized":False,"production_pooling_authorized":False}

def simulate_shift_scenarios(*, n_streams:int=100, horizon:int=100, change_time:int=51, alpha:float=.05, seed:int=20261108)->dict:
    if n_streams<20 or horizon<30 or not 1<change_time<=horizon: raise ValueError("invalid simulation dimensions")
    rng=np.random.default_rng(seed)
    null=[rng.uniform(size=horizon).tolist() for _ in range(n_streams)]
    shifted=[]
    for _ in range(n_streams):
        p=np.concatenate([rng.uniform(size=change_time-1),rng.beta(.35,1,size=horizon-change_time+1)])
        shifted.append(p.tolist())
    out=evaluate_shift_streams(null,shifted,change_time=change_time,alpha=alpha,betting_fraction=.5)
    out.update({"seed":seed,"data_generator":"uniform p-values under null; post-change Beta(0.35,1) evidence stream under alternative","beta_alternative_is_not_a_reference-validity_claim":True})
    return out
