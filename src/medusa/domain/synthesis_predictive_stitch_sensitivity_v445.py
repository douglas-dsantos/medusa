"""V4.45 predeclared geometric epoch and alpha schedule sensitivity."""
from __future__ import annotations
import math
from typing import Any, Iterable
import numpy as np
from scipy.special import zeta
from medusa.domain import synthesis_predictive_seqheavy_v443 as v443
from medusa.domain import synthesis_predictive_seqheavy_v442 as v442
VERSION="4.45.0"; METHOD_VERSION="1.0.0"; SCHEMA="medusa.v445.epoch-schedule-sensitivity.v1"

def epoch_partition(n:int, growth_factor:int=2, initial_width:int=1)->list[tuple[int,int]]:
    if isinstance(n,bool) or not isinstance(n,int) or not 1<=n<=v443.MAX_STREAM_LENGTH: raise ValueError("invalid n")
    if isinstance(growth_factor,bool) or not isinstance(growth_factor,int) or not 2<=growth_factor<=8: raise ValueError("growth_factor must be integer 2..8")
    if isinstance(initial_width,bool) or not isinstance(initial_width,int) or initial_width<1: raise ValueError("initial_width must be positive integer")
    out=[]; start=0; width=initial_width
    while start<n:
        end=min(n,start+width); out.append((start,end)); start=end; width*=growth_factor
    return out

def power_law_epoch_weights(count:int, exponent:float=2.0)->np.ndarray:
    if isinstance(count,bool) or not isinstance(count,int) or count<1: raise ValueError("count must be positive")
    g=float(exponent)
    if not math.isfinite(g) or g<=1: raise ValueError("exponent must be >1")
    j=np.arange(1,count+1,dtype=float)
    return (j**(-g))/float(zeta(g,1.0))

def stitched_schedule_cs(observations:Any,*,alpha:float=.05,moment_order:float=2.0,moment_upper_bounds:Any,bound_source:str,predeclared:bool,growth_factor:int=2,initial_width:int=1,alpha_power:float=2.0,evaluation_times:Iterable[int]|None=None,reference_mean:float|None=None)->dict[str,Any]:
    x=v442._finite_1d(observations); a=v442._validate_alpha(alpha)
    bounds=v443._validate_bound_path(moment_upper_bounds,x.size)
    if not predeclared: raise ValueError("predeclared=True is required")
    if len(str(bound_source).strip())<8: raise ValueError("bound_source provenance is required")
    epochs=epoch_partition(x.size,growth_factor,initial_width); weights=power_law_epoch_weights(len(epochs),alpha_power)
    times=list(range(1,x.size+1)) if evaluation_times is None else [int(t) for t in evaluation_times]
    if not times or times!=sorted(set(times)) or any(t<1 or t>x.size for t in times): raise ValueError("invalid evaluation_times")
    pts=[]
    for t in times:
        active=[]
        for j,(s,e) in enumerate(epochs):
            if s>=t: break
            stop=min(e,t)
            r=v443.catoni_mean_confidence_sequence_predictable_bounds(x[s:stop],alpha=a*weights[j],moment_order=moment_order,moment_upper_bounds=np.full(stop-s,float(np.max(bounds[s:e])),dtype=float),bound_source=bound_source,predeclared=True,evaluation_times=[stop-s])
            q=r['points'][0]; active.append({'epoch':j+1,'alpha':float(a*weights[j]),'epoch_predeclared_max_bound':float(np.max(bounds[s:e])),'lower':q['lower'],'upper':q['upper']})
        lo=max(z['lower'] for z in active); hi=min(z['upper'] for z in active); empty=lo>hi
        pts.append({'t':t,'lower':None if empty else float(lo),'upper':None if empty else float(hi),'width':None if empty else float(hi-lo),'empty':bool(empty),'epoch_intersections':active})
    return {'schema':SCHEMA,'application_version':VERSION,'method_version':METHOD_VERSION,'growth_factor':growth_factor,'initial_width':initial_width,'alpha_power':float(alpha_power),'alpha_weight_sum':float(weights.sum()),'epochs':[{'start':s+1,'end':e,'alpha':float(a*weights[i])} for i,(s,e) in enumerate(epochs)],'evaluation_times':times,'points':pts,'simultaneous_validity':'union bound over epochs and the predeclared schedule; each epoch component is a valid V4.43 confidence sequence','synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}

def compare_predeclared_epoch_schedules(observations:Any,*,schedules:list[dict[str,Any]],alpha:float=.05,moment_order:float=2.0,moment_upper_bounds:Any,bound_source:str,predeclared:bool,evaluation_times:Iterable[int]|None=None)->dict[str,Any]:
    if not predeclared or not isinstance(schedules,list) or not schedules: raise ValueError("a nonempty predeclared schedule list is required")
    labels=[str(x.get('label','')).strip() for x in schedules]
    if any(not x for x in labels) or len(set(labels))!=len(labels): raise ValueError("schedule labels must be unique")
    per_alpha=v442._validate_alpha(alpha)/len(schedules); out=[]
    for s in schedules:
        r=stitched_schedule_cs(observations,alpha=per_alpha,moment_order=moment_order,moment_upper_bounds=moment_upper_bounds,bound_source=bound_source,predeclared=True,growth_factor=s['growth_factor'],initial_width=s.get('initial_width',1),alpha_power=s.get('alpha_power',2.0),evaluation_times=evaluation_times)
        out.append({'label':s['label'],'result':r})
    directions=[]
    for item in out:
        last=item['result']['points'][-1]
        directions.append('empty' if last['empty'] else ('positive' if last['lower']>0 else ('negative' if last['upper']<0 else 'includes_zero')))
    return {'schema':SCHEMA+'.sensitivity','application_version':VERSION,'alpha_family':float(alpha),'alpha_per_schedule':float(per_alpha),'schedule_count':len(schedules),'direction_stable':len(set(directions))==1,'directions':directions,'schedules':out,'predeclared':True,'synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}
