"""Model-checked reuse of retained saturated-cap backward-Euler histories."""
from pathlib import Path

from hydrology.a1_cap_reference import CapReference
from validation.reference_history import sha256


def load_cache(path,expected_sha256,assembled,rain,caps,initial,duration,panels):
    import numpy as np
    path=Path(path)
    if sha256(path)!=expected_sha256 or panels not in (2048,4096):raise ValueError('Exact reviewed cache hash and panel count required.')
    name='coarse' if panels==2048 else 'fine';ref=CapReference.__new__(CapReference);ref.s=np.array(assembled['stiffness_m2_day']);ref.c=np.array(assembled['capacity_m2']);ref.q=np.array(rain);ref.caps=dict(caps);ref.initial=np.array(initial);ref.duration=duration;ref.panels=panels;ref.dt=duration/panels
    with np.load(path,allow_pickle=False) as data:
        ref.values=data[f'head_increment_{name}_m'].copy();ref.reactions=data[f'reaction_{name}_m3_day'].copy();times=data[f'time_{name}_days'].copy()
    n=len(initial)
    if ref.values.shape!=(panels+1,n) or ref.reactions.shape!=(panels+1,n) or times.shape!=(panels+1,) or any(not np.all(np.isfinite(a)) for a in (ref.values,ref.reactions,times)) or duration<=0 or np.any(ref.c<=0):raise ValueError('Finite complete reference cache required.')
    errors=dict(initial_head_m=float(np.max(np.abs(ref.values[0]-ref.initial))),initial_reaction_m3_day=float(np.max(np.abs(ref.reactions[0]))),time_day=float(np.max(np.abs(times-np.arange(panels+1)*ref.dt))))
    ref.matrix=np.diag(ref.c/ref.dt)+ref.s
    errors['stationarity_m3_day']=float(np.max(np.abs(ref.values[1:]@ref.matrix.T+ref.reactions[1:]-ref.values[:-1]*(ref.c/ref.dt)-ref.q)))
    errors['dual_m3_day']=max(-float(np.min(ref.reactions)),0.)
    errors['primal_head_m']=max([max(float(np.max(ref.values[:,i]-cap)),0.) for i,cap in caps.items()] or [0.])
    errors['complementarity_m4_day']=max([float(np.max(np.abs((cap-ref.values[:,i])*ref.reactions[:,i]))) for i,cap in caps.items()] or [0.])
    free=[i for i in range(n) if i not in caps];errors['noncap_reaction_m3_day']=float(np.max(np.abs(ref.reactions[:,free]))) if free else 0.
    limits=dict(initial_head_m=1e-15,initial_reaction_m3_day=1e-9,time_day=1e-15,stationarity_m3_day=1e-9,dual_m3_day=1e-9,primal_head_m=1e-12,complementarity_m4_day=1e-12,noncap_reaction_m3_day=1e-9);criteria={k:errors[k]<=v for k,v in limits.items()};review=dict(passed=all(criteria.values()),errors=errors,limits=limits,criteria=criteria,cache=str(path.resolve()),cache_sha256=expected_sha256,panels=panels,reference_rerun=False)
    if not review['passed']:raise ValueError('Retained cache does not satisfy the current model/initial/boundary KKT gates: '+str(review))
    ref.KKT=max(errors['stationarity_m3_day'],errors['dual_m3_day'],errors['noncap_reaction_m3_day']);ref.active={i for i in caps if ref.reactions[-1,i]>1e-9};ref.maximum_iterations=None
    return ref,review
