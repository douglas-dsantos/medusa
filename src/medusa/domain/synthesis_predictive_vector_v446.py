"""V4.46 simultaneous vector mean rectangles via coordinatewise Catoni CSs."""
from __future__ import annotations
import math
from typing import Any, Iterable
import numpy as np
from medusa.domain import synthesis_predictive_seqheavy_v443 as v443
from medusa.domain import synthesis_predictive_seqheavy_v442 as v442
VERSION='4.46.0'; METHOD_VERSION='1.0.0'; SCHEMA='medusa.v446.simultaneous-vector-catoni.v1'

def simultaneous_vector_catoni_rectangle(observations:Any,*,coordinate_names:list[str],alpha:float=.05,moment_order:float=2.0,moment_upper_bounds:list[Any],bound_sources:list[str],predeclared:bool,evaluation_times:Iterable[int]|None=None,reference_means:Iterable[float]|None=None)->dict[str,Any]:
    x=np.asarray(observations,dtype=float)
    if x.ndim!=2 or x.shape[0]<1 or x.shape[1]<1 or not np.all(np.isfinite(x)): raise ValueError('observations must be a finite n x d matrix')
    n,d=x.shape
    if not isinstance(coordinate_names,list) or len(coordinate_names)!=d or len(set(coordinate_names))!=d or any(not str(z).strip() for z in coordinate_names): raise ValueError('coordinate_names must be unique and match d')
    if not isinstance(moment_upper_bounds,list) or len(moment_upper_bounds)!=d or not isinstance(bound_sources,list) or len(bound_sources)!=d: raise ValueError('one moment bound and source are required per coordinate')
    if not predeclared: raise ValueError('predeclared=True is required')
    refs=[None]*d if reference_means is None else list(reference_means)
    if len(refs)!=d: raise ValueError('reference_means must match coordinate count')
    a=v442._validate_alpha(alpha); per=a/d; coords=[]
    for j in range(d):
        r=v443.catoni_mean_confidence_sequence_predictable_bounds(x[:,j],alpha=per,moment_order=moment_order,moment_upper_bounds=moment_upper_bounds[j],bound_source=bound_sources[j],predeclared=True,evaluation_times=evaluation_times,reference_mean=refs[j])
        coords.append({'coordinate':coordinate_names[j],'alpha':per,'sequence':r})
    times=coords[0]['sequence']['evaluation_times']
    if any(c['sequence']['evaluation_times']!=times for c in coords): raise RuntimeError('coordinate prefix mismatch')
    rectangles=[]
    for i,t in enumerate(times):
        rectangles.append({'t':t,'lower':{c['coordinate']:c['sequence']['points'][i]['lower'] for c in coords},'upper':{c['coordinate']:c['sequence']['points'][i]['upper'] for c in coords},'contains_reference_vector_for_validation_only':(all(c['sequence']['points'][i]['contains_reference_mean_for_validation_only'] is True for c in coords) if reference_means is not None else None)})
    return {'schema':SCHEMA,'application_version':VERSION,'method_version':METHOD_VERSION,'n_observations':n,'dimension':d,'alpha':a,'alpha_per_coordinate':per,'familywise_confidence_level':1-a,'dependence_handling':'arbitrary cross-coordinate dependence allowed by Bonferroni; each coordinate must satisfy its own conditional moment assumption','coordinates':coords,'simultaneous_rectangles':rectangles,'synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}
