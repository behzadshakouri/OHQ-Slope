"""Same physical BE equations with stable water increments and a head Jacobian.

The A1 material contract here has n*m>1. At zero, capacity uses the right
specific-storage branch; active zero-pressure heads are fixed, not differentiated.
No inverse water-to-head derivative or nonlinear convexity claim is used.
"""
import math

from hydrology.a1_nonlinear_cap_reference import ElementLaw
from hydrology.a1_material import reference

INTERNAL_STOP=2e-11


def water_increment(head,old_head,p):
    """W(head)-W(old), cancelling constant residual water before rounding."""
    if head==old_head:return 0.
    s0=max(-old_head,0.);s1=max(-head,0.);a0=(p['alpha']*s0)**p['n'];a1=(p['alpha']*s1)**p['n'];log0=math.log1p(a0)
    if s0>0 and .5<s1/s0<2:
        da=a0*math.expm1(p['n']*math.log1p((s1-s0)/s0));dlog=math.log1p(da/(1+a0))
    else:dlog=math.log1p(a1)-log0
    dse=math.exp(-p['m']*log0)*math.expm1(-p['m']*dlog)
    return p['porosity']*(p['maximum_saturation']-p['residual_saturation'])*dse+p['specific_storage']*(max(head,0.)-max(old_head,0.))


class PreciseLaw(ElementLaw):
    def __init__(self,geometry,variant):
        super().__init__(geometry,variant)
        if self.material['n']*self.material['m']<=1:raise ValueError('Declared A1 finite-zero conductivity-slope domain requires n*m>1.')

    def increment(self,head,old):
        import numpy as np
        return np.array([v*water_increment(float(h),float(h0),self.material) for h,h0,v in zip(head,old,self.geometry['lumped_volume_m3'])])

    def pressure_jacobian(self,pressure):
        import numpy as np
        self.evaluate(pressure);p=self.material;n=len(pressure);dk=[];c=[];ky=[];gap=p['porosity']*(p['maximum_saturation']-p['residual_saturation']);m,nn,L,alpha=p['m'],p['n'],p['L'],p['alpha'];Ks=p['K_sat_original']
        for h,volume in zip(pressure,self.geometry['lumped_volume_m3']):
            h=float(h);ky.append(reference(h,p)['conductivity_y'])
            if h>=0:c.append(volume*p['specific_storage']);dk.append(0.);continue
            s=-h;a=(alpha*s)**nn;log=math.log1p(a);w=-math.expm1(m*(math.log(a)-log));c.append(volume*gap*m*nn*alpha**nn*s**(nn-1)*math.exp(-(m+1)*log));dk.append(Ks*m*nn*(L*alpha**nn*s**(nn-1)*math.exp(-(m*L+1)*log)*w*w+2*alpha**(nn*m)*s**(nn*m-1)*math.exp(-(m*L+m+1)*log)*w))
        total=[h+z for h,(_,z) in zip(pressure,self.geometry['nodes_m'])];jac=np.zeros((n,n))
        for element in self.geometry['elements']:
            ids=element['nodes'];mult=self.variant['regions'][element['material_region_id']]['native_material']['layer_multiplier'];mean=math.fsum(ky[i] for i in ids)/3;gx=math.fsum(element['gradient_x'][j]*total[i] for j,i in enumerate(ids));gz=math.fsum(element['gradient_z'][j]*total[i] for j,i in enumerate(ids))
            for li,i in enumerate(ids):
                force=element['area_m2']*(p['aniso_ratio']*element['gradient_x'][li]*gx+element['gradient_z'][li]*gz)
                for lj,j in enumerate(ids):
                    shape=element['area_m2']*(p['aniso_ratio']*element['gradient_x'][li]*element['gradient_x'][lj]+element['gradient_z'][li]*element['gradient_z'][lj]);jac[i,j]+=mult*(mean*shape+force*dk[j]/3)
        return jac,np.array(c)


def step(law,old_pressure,rain,caps,dt,active=()):
    import numpy as np
    old=np.asarray(old_pressure,dtype=float);q=np.asarray(rain,dtype=float);h=old.copy();n=len(h);working=set(active);total_newton=0
    if not math.isfinite(dt) or dt<=0 or q.shape!=(n,) or not np.all(np.isfinite(q)) or not working<=set(caps) or any(not 0<=i<n or not math.isfinite(v) or old[i]>v+1e-10 for i,v in caps.items()):raise ValueError('Finite positive step and feasible physical state/caps required.')
    xold,_=law.evaluate(old)
    def balance(value):
        _,f=law.evaluate(value);return law.increment(value,old)/dt+f-q
    for outer in range(30):
        for i in working:h[i]=caps[i]
        free=[i for i in range(n) if i not in working]
        for iteration in range(50):
            total_newton+=1;r=balance(h);norm=max([abs(r[i]) for i in free] or [0.])
            if norm<=INTERNAL_STOP:break
            jf,c=law.pressure_jacobian(h);a=jf+np.diag(c/dt);direction=np.linalg.solve(a[np.ix_(free,free)],-r[free]);accepted=False
            for backtrack in range(25):
                candidate=h.copy();candidate[free]+=direction*(.5**backtrack)
                try:rr=balance(candidate);new_norm=max(abs(rr[i]) for i in free)
                except ValueError:continue
                if new_norm<=INTERNAL_STOP or new_norm<norm*(1-1e-4*.5**backtrack):h=candidate;accepted=True;break
            if not accepted:raise ValueError(f'Precise reference line search failed (outer{outer}, iteration{iteration}, residual{norm}).')
        else:raise ValueError('Precise reference Newton budget exceeded.')
        excess=[i for i,v in caps.items() if i not in working and h[i]>v+1e-11]
        if excess:working.add(max(excess,key=lambda i:h[i]-caps[i]));continue
        r=balance(h);negative=[i for i in working if -r[i]<-1e-10]
        if negative:working.remove(min(negative,key=lambda i:-r[i]));continue
        reaction=np.zeros(n)
        for i in working:reaction[i]=-r[i]
        water,force=law.evaluate(h);inc=law.increment(h,old);gaps={i:law.geometry['lumped_volume_m3'][i]*reference(caps[i],law.material)['water_content']-water[i] for i in caps};review=dict(balance_m3_day=float(max(abs(r+reaction))),negative_reaction_m3_day=float(max([max(-reaction[i],0.) for i in caps] or [0.])),cap_excess_m=float(max([max(h[i]-v,0.) for i,v in caps.items()] or [0.])),complementarity_m3_day=float(max([abs(min(reaction[i],gaps[i]/dt)) for i in caps] or [0.])),stable_local_water_m3=float(max(abs(inc-dt*(q-force-reaction)))),output_local_water_m3=float(max(abs(water-xold-dt*(q-force-reaction)))),spatial_sum_m3_day=abs(math.fsum(force)),newton_iterations=total_newton,active_set_iterations=outer+1,internal_stop_m3_day=INTERNAL_STOP)
        limits=dict(balance_m3_day=1e-8,negative_reaction_m3_day=1e-10,cap_excess_m=1e-10,complementarity_m3_day=1e-8,stable_local_water_m3=1e-10,output_local_water_m3=1e-10,spatial_sum_m3_day=1e-10);review.update(limits=limits,criteria={key:bool(review[key]<=v) for key,v in limits.items()});review['passed']=all(review['criteria'].values())
        if not review['passed']:raise ValueError('Precise reference physical acceptance failed: '+str(review))
        return h,water,reaction,working,review
    raise ValueError('Precise reference active-set budget exceeded.')
