"""V4.52 synthetic stress diagnostics for common-mean and conditional assumptions."""
from __future__ import annotations
import math
import numpy as np
from medusa.domain import synthesis_predictive_seqheavy_v443 as v443
from medusa.domain import synthesis_predictive_seqheavy_v442 as v442
VERSION='4.52.0'; METHOD_VERSION='1.0.0'; SCHEMA='medusa.v452.assumption-violation-stress.v1'

def _draw(rng,kind,n):
    if kind=='valid_iid_common_mean': return rng.normal(0,1,n),True,'iid normal with common mean zero and variance one'
    if kind=='mean_drift': return rng.normal(np.linspace(-.75,.75,n),1,n),False,'normal observations with linearly drifting conditional mean'
    if kind=='ar1_conditional_dependence':
        e=rng.normal(0,math.sqrt(1-.7**2),n); x=np.zeros(n)
        for i in range(1,n): x[i]=.7*x[i-1]+e[i]
        return x,False,'stationary AR(1) with nonconstant conditional mean given past'
    raise ValueError('unknown scenario')

def run_assumption_violation_stress(*,streams_per_scenario:int=50,max_time:int=100,seed:int=20261122)->dict:
    if isinstance(streams_per_scenario,bool) or not isinstance(streams_per_scenario,int) or streams_per_scenario<20: raise ValueError('streams_per_scenario must be >=20')
    if isinstance(max_time,bool) or not isinstance(max_time,int) or max_time<20: raise ValueError('max_time must be >=20')
    scenarios=['valid_iid_common_mean','mean_drift','ar1_conditional_dependence']; rows=[]
    for kind in scenarios:
        covered=0; widths=[]
        for i in range(streams_per_scenario):
            rng=np.random.default_rng(v442._stable_seed(seed,f'{kind}|{i}')); x,valid,_=_draw(rng,kind,max_time)
            # Applying a valid-IID envelope to violations is intentionally a stress,
            # not an inferential claim. All outputs are marked assumption-violating.
            r=v443.catoni_mean_confidence_sequence_predictable_bounds(x,alpha=.05,moment_order=2,moment_upper_bounds=1.1,bound_source='known iid normal bound used as a deliberate stress comparator',predeclared=True,evaluation_times=[max_time],reference_mean=0.0)
            pt=r['points'][0]; covered+=int(pt['contains_reference_mean_for_validation_only']); widths.append(pt['width'])
        rows.append({'scenario':kind,'assumptions_satisfied_by_design':kind=='valid_iid_common_mean','streams':streams_per_scenario,'terminal_zero_coverage_rate':covered/streams_per_scenario,'mean_terminal_width':float(np.mean(widths)),'interpretation':'theory-linked diagnostic' if kind=='valid_iid_common_mean' else 'deliberate assumption violation; no confidence-sequence guarantee applies'})
    return {'schema':SCHEMA,'application_version':VERSION,'method_version':METHOD_VERSION,'max_time':max_time,'scenarios':rows,'limitations':'finite synthetic stress only; empirical inclusion frequencies under violations are not a calibration guarantee','synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}
