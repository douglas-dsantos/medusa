"""V4.47 simultaneous Catoni sequences for predeclared linear contrasts."""
from __future__ import annotations
from hashlib import sha256
from typing import Any, Iterable
import numpy as np
from medusa.domain import synthesis_predictive_seqheavy_v443 as v443
from medusa.domain import synthesis_predictive_seqheavy_v442 as v442
VERSION='4.47.0'; METHOD_VERSION='1.0.0'; SCHEMA='medusa.v447.simultaneous-contrast-catoni.v1'

def simultaneous_contrast_sequences(score_matrix:Any,*,contrast_matrix:Any,contrast_labels:list[str],moment_order:float=2.0,moment_upper_bounds:list[Any],bound_sources:list[str],alpha:float=.05,predeclared:bool,evaluation_times:Iterable[int]|None=None)->dict[str,Any]:
    s=np.asarray(score_matrix,dtype=float); c=np.asarray(contrast_matrix,dtype=float)
    if s.ndim!=2 or c.ndim!=2 or not np.all(np.isfinite(s)) or not np.all(np.isfinite(c)) or s.shape[1]!=c.shape[1]: raise ValueError('score_matrix and contrast_matrix must be finite with matching method dimension')
    n,m=s.shape; k=c.shape[0]
    if k<1 or not isinstance(contrast_labels,list) or len(contrast_labels)!=k or len(set(contrast_labels))!=k: raise ValueError('contrast_labels must be unique and match contrast rows')
    if len(moment_upper_bounds)!=k or len(bound_sources)!=k: raise ValueError('one direct bound and source required per contrast')
    if not predeclared: raise ValueError('contrasts and bounds must be predeclared')
    if np.any(np.all(c==0,axis=1)): raise ValueError('zero contrast rows are not informative')
    alpha0=v442._validate_alpha(alpha); per=alpha0/k; results=[]
    for j in range(k):
        stream=s@c[j]
        r=v443.catoni_mean_confidence_sequence_predictable_bounds(stream,alpha=per,moment_order=moment_order,moment_upper_bounds=moment_upper_bounds[j],bound_source=bound_sources[j],predeclared=True,evaluation_times=evaluation_times)
        results.append({'label':contrast_labels[j],'contrast_coefficients':c[j].tolist(),'alpha':per,'sequence':r})
    return {'schema':SCHEMA,'application_version':VERSION,'method_version':METHOD_VERSION,'n_replications':n,'method_count':m,'contrast_count':k,'alpha':alpha0,'alpha_per_contrast':per,'contrast_matrix_sha256':sha256(c.astype('<f8').tobytes()).hexdigest(),'simultaneous_validity':'Bonferroni across predeclared contrast rows and time-uniform Catoni component sequences','contrasts':results,'synthetic_only':True,'clinical_use_authorized':False,'production_pooling_authorized':False}
