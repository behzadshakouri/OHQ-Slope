"""Independent augmented generic-water residual and finite-radius diagnostics.

Spatial and rigid rows only. This does not claim a classical Jacobian at zero
pressure, run OHQ, or implement the source's lagged boundary switch.
"""
import math

from hydrology.a1_nonlinear_cap_reference import ElementLaw
from hydrology.a1_material import reference
from hydrology.a1_scaled_water import MU, REACTION_SCALE
from hydrology.a1_zero_cap import head_from_water, W_TOL

TAU=.01


class AugmentedResidual:
    def __init__(self, nodal, variant):
        self.nodal=nodal;self.law=ElementLaw(nodal['geometry'],variant)
        self.n=len(nodal['geometry']['nodes_m']);self.caps=list(map(int,nodal['pressure_caps']))
        self.cap_eta={i:self.law.geometry['lumped_volume_m3'][i]*reference(nodal['pressure_caps'][str(i)]['head_cap_m'],self.law.material)['water_content']/MU for i in self.caps}

    def encode(self, water, reaction):
        import numpy as np
        if len(water)!=self.n or len(reaction)!=self.n:raise ValueError('Complete physical water/reaction state required.')
        if any(reaction[i]!=0 for i in range(self.n) if i not in self.caps):raise ValueError('Reaction must have a registered owner.')
        return np.array([*(v/MU for v in water),10/MU,10/MU,*(1+reaction[i]/REACTION_SCALE for i in self.caps)])

    def decode(self, eta):
        return [head_from_water(MU*eta[i]/v,self.law.material) for i,v in enumerate(self.law.geometry['lumped_volume_m3'])]

    def parts(self, eta):
        import numpy as np
        if len(eta)!=self.n+2+len(self.caps) or not all(math.isfinite(x) for x in eta):raise ValueError('Finite augmented state required.')
        heads=self.decode(eta);_,force=self.law.evaluate(heads)
        reactions={i:REACTION_SCALE*(eta[self.n+2+j]-1) for j,i in enumerate(self.caps)}
        gaps={i:MU*(self.cap_eta[i]-eta[i]) for i in self.caps}
        constraints={i:min(reactions[i],gaps[i]/TAU) for i in self.caps}
        soil=np.array([(f-q)/MU for f,q in zip(force,self.nodal['rain_total_m3_day'])])
        for i in self.caps:soil[i]+=reactions[i]/MU
        result=np.array([*soil,math.fsum(self.nodal['rain_total_m3_day'])/MU,-math.fsum(reactions[i]+constraints[i] for i in self.caps)/MU,*(constraints[i]/MU for i in self.caps)])
        return result,dict(head_m=heads,force_m3_day=force.tolist(),reaction_m3_day=reactions,water_gap_m3=gaps,constraint_m3_day=constraints)

    def boundary(self, eta):
        import numpy as np
        _,p=self.parts(eta);a=np.zeros((len(eta),len(eta)))
        for j,i in enumerate(self.caps):
            u=self.n+2+j;e=p['reaction_m3_day'][i];gap=p['water_gap_m3'][i]/TAU
            if e==gap:raise ValueError('Min tie requires a separately declared directional/generalized derivative.')
            de=REACTION_SCALE if e<gap else 0.;di=0. if e<gap else -MU/TAU
            a[i,u]=REACTION_SCALE/MU;a[self.n+1,u]=-(REACTION_SCALE+de)/MU;a[u,u]=de/MU
            a[self.n+1,i]=-di/MU;a[u,i]=di/MU
        return a

    def bands(self, eta, expected_heads):
        decoded=self.decode(eta);rows=[]
        for i,(h,target,v) in enumerate(zip(decoded,expected_heads,self.law.geometry['lumped_volume_m3'])):
            w=reference(float(target),self.law.material)['water_content'];lo=head_from_water(w-W_TOL,self.law.material);hi=head_from_water(w+W_TOL,self.law.material)
            rows.append(dict(node=i,expected_head_m=float(target),decoded_head_m=h,point_error_m=abs(h-target),lower_head_m=lo,upper_head_m=hi,band_width_m=hi-lo,water_content_error=abs(MU*eta[i]/v-w),passed=bool(lo<=h<=hi)))
        return rows


def finite_radius(model, eta, relative):
    import numpy as np
    result=np.empty((len(eta),len(eta)));conservation=0.
    for i in range(len(eta)):
        delta=relative*max(abs(eta[i]),1e-12);plus=eta.copy();minus=eta.copy();plus[i]+=delta;minus[i]-=delta
        rp,_=model.parts(plus);rm,_=model.parts(minus);result[:,i]=(rp-rm)/(plus[i]-minus[i]);conservation=max(conservation,abs(math.fsum(rp)),abs(math.fsum(rm)))
    return result,conservation
