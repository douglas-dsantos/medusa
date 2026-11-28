"""V4.51 deterministic moment-bound schedules from pre-outcome covariates."""
from __future__ import annotations
from hashlib import sha256
import math
import numpy as np
from medusa.domain import synthesis_predictive_seqheavy_v443 as v443
VERSION='4.51.0'; METHOD_VERSION='1.0.0'; SCHEMA='medusa.v451.predictable-covariate-bound-schedule.v1'

def build_predictable_bound_schedule(covariates,*,moment_order:float,rule:str,intercept:float,slope:float,bound_source:str,predeclared:bool)->dict:
    z=np.asarray(covariates,dtype=float); p=float(moment_order); a=float(intercept); b=float(slope)
    if z.ndim!=1 or z.size==0 or not np.all(np.isfinite(z)): raise ValueError('covariates must be finite vector available before outcomes')
    if not 1<p<=2 or not math.isfinite(p): raise ValueError('moment_order must be in (1,2]')
    if rule not in {'intercept_plus_abs_power','intercept_plus_square'}: raise ValueError('unsupported deterministic rule')
    if not math.isfinite(a) or a<=0 or not math.isfinite(b) or b<0: raise ValueError('intercept must be positive and slope nonnegative')
    if not predeclared or len(str(bound_source).strip())<8: raise ValueError('predeclared source/provenance required')
    term=np.abs(z)**p if rule=='intercept_plus_abs_power' else z*z
    bounds=a+b*term
    if not np.all(np.isfinite(bounds)) or np.any(bounds<=0): raise ValueError('constructed bounds must be finite positive')
    return {'schema':SCHEMA,'application_version':VERSION,'moment_order':p,'rule':rule,'intercept':a,'slope':b,'bounds':bounds.tolist(),'covariate_sha256':sha256(z.astype('<f8').tobytes()).hexdigest(),'bound_sha256':sha256(bounds.astype('<f8').tobytes()).hexdigest(),'bound_source':bound_source,'predeclared':True,'predictability_contract':'covariates and deterministic rule must be known before each corresponding outcome; this helper does not prove conditional moment dominance','synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}

def run_with_predictable_covariate_bounds(observations,covariates,*,alpha:float=.05,moment_order:float,rule:str,intercept:float,slope:float,bound_source:str,predeclared:bool,evaluation_times=None)->dict:
    x=np.asarray(observations,dtype=float); z=np.asarray(covariates,dtype=float)
    if x.ndim!=1 or z.ndim!=1 or x.size!=z.size: raise ValueError('observations and predictable covariates must be aligned vectors')
    protocol=build_predictable_bound_schedule(z,moment_order=moment_order,rule=rule,intercept=intercept,slope=slope,bound_source=bound_source,predeclared=predeclared)
    seq=v443.catoni_mean_confidence_sequence_predictable_bounds(x,alpha=alpha,moment_order=moment_order,moment_upper_bounds=protocol['bounds'],bound_source=bound_source,predeclared=True,evaluation_times=evaluation_times)
    return {'schema':SCHEMA+'.run','application_version':VERSION,'bound_protocol':protocol,'confidence_sequence':seq,'synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}
