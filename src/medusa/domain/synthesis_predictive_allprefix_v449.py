"""V4.49 all-prefix false-crossing diagnostics for Catoni sequences."""
from __future__ import annotations
import math
import numpy as np
from scipy import stats
from medusa.domain import synthesis_predictive_seqheavy_v442 as v442
from medusa.domain import synthesis_predictive_seqheavy_v443 as v443
VERSION='4.49.0'; METHOD_VERSION='1.0.0'; SCHEMA='medusa.v449.all-prefix-null-stress.v1'

def wilson(successes:int,total:int,alpha:float=.05)->tuple[float,float]:
    if total<=0: raise ValueError('total must be positive')
    z=float(stats.norm.ppf(1-alpha/2)); p=successes/total; den=1+z*z/total
    c=(p+z*z/(2*total))/den; h=z*math.sqrt(p*(1-p)/total+z*z/(4*total*total))/den
    return max(0,c-h),min(1,c+h)

def run_all_prefix_null_stress(*,streams_per_scenario:int=50,max_time:int=100,alpha:float=.05,seed:int=20261119)->dict:
    if isinstance(streams_per_scenario,bool) or not isinstance(streams_per_scenario,int) or streams_per_scenario<20: raise ValueError('streams_per_scenario must be >=20')
    if isinstance(max_time,bool) or not isinstance(max_time,int) or not 20<=max_time<=v442.MAX_STREAM_LENGTH: raise ValueError('max_time outside supported range')
    a=v442._validate_alpha(alpha); scenarios=['normal_variance_1','student_t3_unit_variance','contaminated_normal','student_t1_6_p1_3']; out=[]
    for sc in scenarios:
        crosses=0; times=[]
        for i in range(streams_per_scenario):
            rng=np.random.default_rng(v442._stable_seed(seed,f'{sc}|allprefix|{i}'))
            x,p,b,source=v442._null_scenario_draw(rng,sc,max_time)
            r=v443.catoni_mean_confidence_sequence_predictable_bounds(x,alpha=a,moment_order=p,moment_upper_bounds=b,bound_source=source,predeclared=True,evaluation_times=range(1,max_time+1),reference_mean=0.0)
            bad=next((pt['t'] for pt in r['points'] if not pt['contains_reference_mean_for_validation_only']),None)
            if bad is not None: crosses+=1; times.append(bad)
        lo,hi=wilson(crosses,streams_per_scenario)
        out.append({'scenario':sc,'streams':streams_per_scenario,'any_prefix_false_crossings':crosses,'empirical_anytime_crossing_rate':crosses/streams_per_scenario,'wilson_95':[lo,hi],'mean_first_crossing_time_if_any':float(np.mean(times)) if times else None})
    return {'schema':SCHEMA,'application_version':VERSION,'method_version':METHOD_VERSION,'alpha_per_sequence':a,'monitoring':'every integer prefix from 1 to max_time','max_time':max_time,'total_streams':streams_per_scenario*len(scenarios),'scenarios':out,'interpretation':'finite Monte Carlo diagnostic; not a proof of theorem validity and not a high-precision type-I error estimate','synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}
