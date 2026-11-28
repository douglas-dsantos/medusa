"""V4.50 audit of declared moment envelopes against known synthetic truths."""
from __future__ import annotations
import math
from hashlib import sha256
import numpy as np
VERSION='4.50.0'; METHOD_VERSION='1.0.0'; SCHEMA='medusa.v450.moment-envelope-audit.v1'

def audit_moment_envelope(true_conditional_moments,declared_upper_bounds,*,moment_order:float,bound_source:str,predeclared:bool,tolerance:float=1e-12)->dict:
    truth=np.asarray(true_conditional_moments,dtype=float); bounds=np.asarray(declared_upper_bounds,dtype=float)
    if truth.ndim!=1 or bounds.ndim!=1 or truth.size==0 or truth.size!=bounds.size: raise ValueError('truth and bound paths must be matching nonempty vectors')
    if not np.all(np.isfinite(truth)) or np.any(truth<0) or not np.all(np.isfinite(bounds)) or np.any(bounds<=0): raise ValueError('moments must be finite and bounds positive')
    p=float(moment_order)
    if not math.isfinite(p) or not 1<p<=2: raise ValueError('moment_order must be in (1,2]')
    if not predeclared or len(str(bound_source).strip())<8: raise ValueError('predeclared bounds with provenance are required')
    tol=float(tolerance)
    if not math.isfinite(tol) or tol<0: raise ValueError('tolerance must be nonnegative')
    ratios=truth/bounds; violated=np.where(truth>bounds*(1+tol))[0].tolist()
    return {'schema':SCHEMA,'application_version':VERSION,'method_version':METHOD_VERSION,'moment_order':p,'n_times':int(truth.size),'bound_min':float(bounds.min()),'bound_max':float(bounds.max()),'max_truth_to_bound_ratio':float(ratios.max()),'violating_time_indices_zero_based':violated,'violation_count':len(violated),'envelope_passed_on_supplied_truth':not bool(violated),'bound_source':bound_source,'predeclared':True,'truth_path_sha256':sha256(truth.astype('<f8').tobytes()).hexdigest(),'bound_path_sha256':sha256(bounds.astype('<f8').tobytes()).hexdigest(),'scope':'deterministic audit against supplied theoretical synthetic truth; cannot verify an unknown real-data conditional moment bound','synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}

def normal_variance_envelope(scales,*,safety_factor:float=1.05,source:str,predeclared:bool)->dict:
    s=np.asarray(scales,dtype=float)
    if s.ndim!=1 or s.size==0 or not np.all(np.isfinite(s)) or np.any(s<=0): raise ValueError('scales must be positive finite vector')
    f=float(safety_factor)
    if not math.isfinite(f) or f<1: raise ValueError('safety_factor must be >=1')
    truth=s*s; bounds=truth*f
    result=audit_moment_envelope(truth,bounds,moment_order=2,bound_source=source,predeclared=predeclared)
    result['generator']='normal with predictable time-specific scale'; result['safety_factor']=f
    return result
