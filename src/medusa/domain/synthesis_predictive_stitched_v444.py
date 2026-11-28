"""MEDUSA V4.44 geometric epoch-stitching for Catoni/p-Catoni sequences.

This is an explicitly named MEDUSA composition: allocate alpha across geometric
epochs, construct a V4.43 time-uniform CS within each epoch, then intersect all
available epoch CSs. It is a union-bound wrapper, not a verbatim implementation
of Fang et al.'s paper-specific stitched boundary.
"""
from __future__ import annotations
import math
from typing import Any, Iterable
import numpy as np
from medusa.domain import synthesis_predictive_seqheavy_v443 as v443

VERSION = "4.44.0"
METHOD_VERSION = "1.0.0"
SCHEMA = "medusa.v444.geometric-epoch-stitched-catoni.v1"

def geometric_epochs(n: int) -> list[tuple[int, int]]:
    if isinstance(n, bool) or not isinstance(n, int) or n < 1 or n > v443.MAX_STREAM_LENGTH:
        raise ValueError(f"n must be in [1, {v443.MAX_STREAM_LENGTH}]")
    out=[]; start=0; width=1
    while start<n:
        end=min(n,start+width)
        out.append((start,end))
        start=end; width*=2
    return out

def epoch_alpha_weights(count: int) -> np.ndarray:
    if isinstance(count,bool) or not isinstance(count,int) or count<1:
        raise ValueError("count must be a positive integer")
    j=np.arange(1,count+1,dtype=float)
    return 6.0/(math.pi**2*j**2)

def stitched_catoni_confidence_sequence(
    observations: Any, *, alpha: float=0.05, moment_order: float=2.0,
    moment_upper_bounds: Any, bound_source: str, predeclared: bool,
    evaluation_times: Iterable[int] | None=None, reference_mean: float | None=None,
) -> dict[str,Any]:
    """Intersect epoch-specific time-uniform Catoni CSs with summable alpha.

    For epoch j, alpha_j=alpha*6/(pi^2*j^2). The weights sum to one.
    Each epoch CS is valid uniformly over prefixes inside that epoch under the
    same constant-mean and predictable conditional-moment assumptions as V4.43.
    A union bound over epochs gives a time-uniform intersection CS. This wrapper
    is not claimed to reproduce the paper-specific stitching construction.
    """
    x=v443.v442._finite_1d(observations)
    a=v443.v442._validate_alpha(alpha)
    bounds=v443._validate_bound_path(moment_upper_bounds,x.size)
    if not isinstance(predeclared,bool) or not predeclared:
        raise ValueError("predeclared=True is required")
    src=str(bound_source).strip()
    if len(src)<8: raise ValueError("bound_source must document an a priori justification")
    p=float(moment_order)
    if not math.isfinite(p) or not 1.0<p<=2.0: raise ValueError("moment_order must be in (1,2]")
    epochs=geometric_epochs(x.size)
    weights=epoch_alpha_weights(len(epochs))
    if evaluation_times is None: times=list(range(1,x.size+1))
    else:
        raw=list(evaluation_times)
        if any(isinstance(t,bool) or not isinstance(t,(int,np.integer)) for t in raw):
            raise ValueError("evaluation_times must be integer prefixes")
        times=[int(t) for t in raw]
        if not times or times!=sorted(set(times)) or any(t<1 or t>x.size for t in times):
            raise ValueError("evaluation_times must be sorted unique valid prefixes")
    points=[]
    epoch_cache={}
    for t in times:
        active=[]
        for j,(start,end) in enumerate(epochs):
            if start>=t: break
            stop=min(end,t)
            seg=x[start:stop]
            # Lock the epoch tuning before observing any outcome in that epoch.
            # The full epoch bound path is predeclared, so its maximum is known
            # at epoch entry and remains fixed across every prefix. The constant
            # envelope dominates all time-specific v_t values in this epoch.
            epoch_max_bound=float(np.max(bounds[start:end]))
            res=v443.catoni_mean_confidence_sequence_predictable_bounds(
                seg,alpha=float(a*weights[j]),moment_order=p,
                moment_upper_bounds=np.full(len(seg),epoch_max_bound),bound_source=src,predeclared=True,
                evaluation_times=[len(seg)],reference_mean=reference_mean,
            )
            row=res["points"][0]
            active.append({"epoch_index":j+1,"start":start+1,"end_observed":stop,
                           "alpha_epoch":float(a*weights[j]),"lower":row["lower"],
                           "upper":row["upper"],"width":row["width"],
                           "epoch_predeclared_max_bound":epoch_max_bound})
        lower=max(r["lower"] for r in active)
        upper=min(r["upper"] for r in active)
        empty=lower>upper
        points.append({"t":t,"lower":None if empty else float(lower),
                       "upper":None if empty else float(upper),
                       "width":None if empty else float(upper-lower),
                       "empty_intersection":bool(empty),
                       "contains_reference_mean_for_validation_only":(
                           bool(lower<=float(reference_mean)<=upper) if reference_mean is not None and not empty else None),
                       "epoch_intersections":active})
    return {"schema":SCHEMA,"application_version":VERSION,"method_version":METHOD_VERSION,
            "method":"MEDUSA geometric epoch-stitching composition of Catoni/p-Catoni CSs",
            "moment_order":p,"alpha":a,"time_uniform_confidence_level":1-a,
            "n_observations":int(x.size),"epochs":[{"start":s+1,"end":e,"length":e-s,
            "alpha_weight":float(weights[i]),"alpha_epoch":float(a*weights[i])} for i,(s,e) in enumerate(epochs)],
            "alpha_weight_sum":float(np.sum(weights)),"evaluation_times":times,"points":points,
            "validity_argument":"Each epoch-specific CS is time-uniform at alpha_j; sum_j alpha_j <= alpha, so the intersection is simultaneously valid by a union bound under common-mean and conditional-moment assumptions.",
            "not_equivalent_to":"The paper-specific stitched boundary in Fang et al.; this is a transparent geometric epoch-wise alpha-spending/intersection wrapper.",
            "assumptions":["constant target mean across all epochs","predeclared valid predictable conditional central-moment bound for every observation","epoch partition and alpha weights fixed before observing the stream","no unmodelled violations of the conditional moment assumption"],
            "synthetic_only":True,"clinical_use_authorized":False,"production_pooling_authorized":False}
