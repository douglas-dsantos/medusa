"""V4.48 partial identification of a clean mean under bounded contamination."""
from __future__ import annotations
import math
from typing import Any, Iterable
from medusa.domain import synthesis_predictive_seqheavy_v443 as v443
from medusa.domain import synthesis_predictive_seqheavy_v442 as v442
VERSION='4.48.0'; METHOD_VERSION='1.0.0'; SCHEMA='medusa.v448.contamination-sensitivity.v1'

def contamination_robust_mean_sequence(observations:Any,*,alpha:float=.05,moment_order:float=2.0,moment_upper_bounds:Any,bound_source:str,predeclared:bool,contamination_fraction_upper:float,contaminant_mean_bounds:tuple[float,float],evaluation_times:Iterable[int]|None=None)->dict[str,Any]:
    eps=float(contamination_fraction_upper); c_lo,c_hi=map(float,contaminant_mean_bounds)
    if not math.isfinite(eps) or not 0<=eps<1: raise ValueError('contamination_fraction_upper must be in [0,1)')
    if not math.isfinite(c_lo) or not math.isfinite(c_hi) or c_lo>c_hi: raise ValueError('contaminant_mean_bounds must be finite and ordered')
    if not predeclared: raise ValueError('contamination assumptions must be predeclared')
    observed=v443.catoni_mean_confidence_sequence_predictable_bounds(observations,alpha=alpha,moment_order=moment_order,moment_upper_bounds=moment_upper_bounds,bound_source=bound_source,predeclared=True,evaluation_times=evaluation_times)
    pts=[]
    for row in observed['points']:
        l,u=row['lower'],row['upper']
        # For m_obs=(1-eps)*mu_clean+eps*mu_cont, with eps in [0,eps_max]
        # and mu_cont in [c_lo,c_hi], extrema occur at eps endpoints.
        lower_candidates=[l,(l-eps*c_hi)/(1-eps)]
        upper_candidates=[u,(u-eps*c_lo)/(1-eps)]
        clean_l=min(lower_candidates); clean_u=max(upper_candidates)
        pts.append({'t':row['t'],'observed_mean_lower':l,'observed_mean_upper':u,'clean_mean_lower':float(clean_l),'clean_mean_upper':float(clean_u),'clean_mean_width':float(clean_u-clean_l)})
    return {'schema':SCHEMA,'application_version':VERSION,'method_version':METHOD_VERSION,'target':'partially identified clean-distribution mean','mixture_model':'F_observed=(1-epsilon)F_clean+epsilon F_contaminant; constant epsilon in [0,epsilon_upper]','contamination_fraction_upper':eps,'contaminant_mean_bounds':[c_lo,c_hi],'observed_mean_sequence':observed,'clean_mean_identification_sequence':pts,'guarantee_scope':'coverage transfers from observed-mixture mean CS to a clean-mean identification set only if the mixture representation and predeclared epsilon/contaminant-mean bounds are valid','synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}
