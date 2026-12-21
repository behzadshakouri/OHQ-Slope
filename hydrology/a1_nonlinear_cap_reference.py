"""Independent pressure-primary nonlinear physical-water backward Euler with caps.

This is a finite-difference Newton/active-set reference, not a convex QP and not
an implementation of the source's lagged boundary algorithm. No OHQ solver or
native Jacobian is used. Positive pressure uses the original specific storage.
"""
import math

from hydrology.a1_element_unsaturated import nodal_material
from hydrology.a1_material import reference


class ElementLaw:
    def __init__(self, geometry, variant):
        self.geometry=geometry;self.variant=variant;self.material=nodal_material(variant)

    def evaluate(self, pressure):
        import numpy as np
        g=self.geometry
        if len(pressure)!=len(g['nodes_m']) or any(not math.isfinite(h) or not -5<h<15 for h in pressure):raise ValueError('Reference pressure outside declared (-5,15)m domain.')
        states=[reference(float(h),self.material) for h in pressure]
        water=np.array([v*r['water_content'] for v,r in zip(g['lumped_volume_m3'],states)])
        head=np.array([h+z for h,(_,z) in zip(pressure,g['nodes_m'])]);ky=[r['conductivity_y'] for r in states];force=np.zeros(len(head))
        for e in g['elements']:
            ids=e['nodes'];mult=self.variant['regions'][e['material_region_id']]['native_material']['layer_multiplier'];k=mult*math.fsum(ky[i] for i in ids)/3
            gx=math.fsum(e['gradient_x'][j]*head[i] for j,i in enumerate(ids));gz=math.fsum(e['gradient_z'][j]*head[i] for j,i in enumerate(ids))
            for j,i in enumerate(ids):force[i]+=e['area_m2']*k*(self.material['aniso_ratio']*e['gradient_x'][j]*gx+e['gradient_z'][j]*gz)
        return water,force


def step(law,old_pressure,rain,caps,dt,active=()):
    """Solve physical BE at free nodes; set bounded heads exactly on active nodes."""
    import numpy as np
    old=np.asarray(old_pressure,dtype=float);q=np.asarray(rain,dtype=float);h=old.copy();n=len(h);working=set(active);total_newton=0
    if not math.isfinite(dt) or dt<=0 or q.shape!=(n,) or not np.all(np.isfinite(q)):raise ValueError('Finite positive physical step required.')
    if not working<=set(caps) or any(not 0<=i<n or not math.isfinite(v) or old[i]>v+1e-10 for i,v in caps.items()):raise ValueError('Feasible pressure/cap/active set required.')
    xold,_=law.evaluate(old)
    def balance(value):
        x,f=law.evaluate(value);return (x-xold)/dt+f-q
    for outer in range(30):
        for i in working:h[i]=caps[i]
        free=[i for i in range(n) if i not in working]
        for iteration in range(50):
            total_newton+=1;r=balance(h);norm=max([abs(r[i]) for i in free] or [0.])
            if norm<=2e-9:break
            jac=np.empty((len(free),len(free)))
            for col,i in enumerate(free):
                delta=1e-6*max(1.,abs(h[i]));hp=h.copy();hm=h.copy();hp[i]+=delta;hm[i]-=delta;jac[:,col]=(balance(hp)[free]-balance(hm)[free])/(2*delta)
            direction=np.linalg.solve(jac,-r[free]);accepted=False
            for backtrack in range(25):
                candidate=h.copy();candidate[free]+=direction*(.5**backtrack)
                try:
                    candidate_balance=balance(candidate);new_norm=max(abs(candidate_balance[i]) for i in free)
                except ValueError:continue
                if new_norm<=2e-9 or new_norm<norm*(1-1e-4*.5**backtrack):h=candidate;accepted=True;break
            if not accepted:raise ValueError(f'Nonlinear reference line search failed (outer{outer}, iteration{iteration}, residual{norm}).')
        else:raise ValueError('Nonlinear reference Newton budget exceeded.')
        excess=[i for i,v in caps.items() if i not in working and h[i]>v+1e-11]
        if excess:working.add(max(excess,key=lambda i:h[i]-caps[i]));continue
        r=balance(h);negative=[i for i in working if -r[i]<-1e-10]
        if negative:working.remove(min(negative,key=lambda i:-r[i]));continue
        reaction=np.zeros(n)
        for i in working:reaction[i]=-r[i]
        water,force=law.evaluate(h);gap={i:law.geometry['lumped_volume_m3'][i]*reference(caps[i],law.material)['water_content']-water[i] for i in caps}
        review=dict(balance_m3_day=float(np.max(np.abs(r+reaction))),negative_reaction_m3_day=max([max(-reaction[i],0.) for i in caps] or [0.]),cap_excess_m=max([max(h[i]-v,0.) for i,v in caps.items()] or [0.]),complementarity_m3_day=max([abs(min(reaction[i],gap[i]/dt)) for i in caps] or [0.]),local_water_m3=float(np.max(np.abs(water-xold-dt*(q-force-reaction)))),spatial_sum_m3_day=abs(math.fsum(force)),newton_iterations=total_newton,active_set_iterations=outer+1)
        limits=dict(balance_m3_day=1e-8,negative_reaction_m3_day=1e-10,cap_excess_m=1e-10,complementarity_m3_day=1e-8,local_water_m3=1e-10,spatial_sum_m3_day=1e-10)
        review['criteria']={k:bool(review[k]<=v) for k,v in limits.items()};review['limits']=limits;review['passed']=all(review['criteria'].values())
        if not review['passed']:raise ValueError('Independent nonlinear step acceptance failed: '+str(review))
        return h,water,reaction,working,review
    raise ValueError('Nonlinear reference active-set budget exceeded.')
