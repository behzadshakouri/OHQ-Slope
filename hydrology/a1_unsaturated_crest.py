"""Independent dry cap-limited travel/implicit references with native A1 Soil."""
from bisect import bisect_right
import math
from pathlib import Path

from hydrology.a1_crest_cap import execute,TEMPLATE
from hydrology.a1_material import reference,TEMPLATE as MATERIAL
from hydrology.a1_unsaturated import capacity
from hydrology.a1_transition import EXCHANGE
from hydrology.column import BINARY
from validation.reference_history import sha256


def specification(variant):
    return dict(material=variant['regions'][3]['native_material'],centre=5.45,crest=5.7,distance=.25,volume=.5,
                cap=5.7+variant['crest_pressure_cap_m'],rain=.72,initial=4.45,initial_pressure=-1.,target_pressure=-.8)


def infiltration(h,s):
    g=reference(h,s['material'])['conductivity_y']/s['distance']
    return min(s['rain'],g*(s['cap']-s['centre']-h))


class TravelReference:
    """Nested Simpson pressure travel; invert partial-panel integrals at each time."""
    def __init__(self,s,panels):
        if not isinstance(panels,int) or panels<64:raise ValueError('At least64 reference panels required.')
        if not s['initial_pressure']<s['target_pressure']<0:raise ValueError('Strictly negative increasing pressure interval required.')
        self.s=s;self.h=[s['initial_pressure']+(s['target_pressure']-s['initial_pressure'])*i/panels for i in range(panels+1)];self.times=[0.]
        for a,b in zip(self.h,self.h[1:]):
            self.times.append(math.fsum([self.times[-1],self.segment(a,b)]))
        self.duration=self.times[-1]
        if self.duration*s['rain']>=9:raise ValueError('Reference would exhaust finite rain bath.')
        if any(infiltration(h,s)<=0 or infiltration(h,s)>=s['rain'] for h in self.h):raise ValueError('Reference must remain dry cap-limited wetting.')

    def integrand(self,h):
        return self.s['volume']*capacity(h,self.s['material'])/infiltration(h,self.s)

    def segment(self,a,b):
        return (b-a)*(self.integrand(a)+4*self.integrand((a+b)/2)+self.integrand(b))/6

    def head(self,t):
        if not math.isfinite(t) or t<0 or t>self.duration+1e-10:raise ValueError('Outside travel-reference interval.')
        if t>=self.duration:return self.h[-1]
        i=max(0,bisect_right(self.times,t)-1);lo,hi=self.h[i:i+2]
        for _ in range(42):
            middle=(lo+hi)/2
            if self.times[i]+self.segment(self.h[i],middle)<t:lo=middle
            else:hi=middle
        return (lo+hi)/2


def implicit_step(previous,dt,s):
    lo=previous;hi=previous+.05
    if hi>=0:raise ValueError('Do not cross saturation in the dry implicit reference.')
    old=reference(previous,s['material'])['water_content']
    def residual(h):return s['volume']*(reference(h,s['material'])['water_content']-old)-dt*infiltration(h,s)
    if not residual(lo)<0<residual(hi):raise ValueError('Dry implicit reference lost its fixed local branch bracket.')
    for _ in range(60):
        mid=(lo+hi)/2
        if residual(mid)<0:lo=mid
        else:hi=mid
    return (lo+hi)/2


def run(folder,variant,steps):
    s=specification(variant);coarse=TravelReference(s,2048);fine=TravelReference(s,4096);s['duration']=fine.duration
    raw,model,initial_storage=execute(folder,s,steps);times=[t/24 for t,v in raw['head']]
    errors=dict(native_vs_implicit_head_m=0.,continuous_head_m=0.,reference_resolution_head_m=0.,global_mass_m3=0.,local_endpoint_ledger_m3=0.,rain_inventory_m3=0.,flow_law_m3_day=0.,face_cap_m=0.,complementarity=0.)
    implicit=s['initial_pressure'];ledger=0.
    for i,t in enumerate(times):
        h=raw['pressure'][i][1];r=raw['rain'][i][1];e=raw['excess'][i][1]
        if i:
            dt=t-times[i-1];implicit=implicit_step(implicit,dt,s);ledger+=dt*(r-e)
        exact=fine.head(t)
        errors['native_vs_implicit_head_m']=max(errors['native_vs_implicit_head_m'],abs(h-implicit))
        errors['continuous_head_m']=max(errors['continuous_head_m'],abs(h-exact))
        errors['reference_resolution_head_m']=max(errors['reference_resolution_head_m'],abs(exact-coarse.head(t)))
        errors['global_mass_m3']=max(errors['global_mass_m3'],abs(math.fsum([raw['storage'][i][1],raw['rain_storage'][i][1],raw['excess_storage'][i][1]])-initial_storage-20))
        errors['local_endpoint_ledger_m3']=max(errors['local_endpoint_ledger_m3'],abs(raw['storage'][i][1]-initial_storage-ledger))
        errors['rain_inventory_m3']=max(errors['rain_inventory_m3'],abs(raw['rain_storage'][i][1]-(10-s['rain']*t)))
        q=infiltration(h,s)
        errors['flow_law_m3_day']=max(errors['flow_law_m3_day'],abs(r-s['rain']),abs(e-(s['rain']-q)))
        errors['face_cap_m']=max(errors['face_cap_m'],abs(raw['face_head'][i][1]-s['cap']))
        errors['complementarity']=max(errors['complementarity'],abs(raw['complementarity'][i][1]))
    limits=dict(native_vs_implicit_head_m=1e-8,reference_resolution_head_m=1e-8,global_mass_m3=1e-10,local_endpoint_ledger_m3=1e-9,rain_inventory_m3=1e-10,flow_law_m3_day=1e-8,face_cap_m=1e-8,complementarity=1e-8)
    criteria={k:errors[k]<=v for k,v in limits.items()}
    criteria.update(strictly_unsaturated=all(v<-.6 for t,v in raw['pressure']),active_cap=all(e>1e-4 for t,e in raw['excess']),nontrivial_wetting=raw['pressure'][-1][1]-s['initial_pressure']>.15)
    return dict(passed=all(criteria.values()),criteria=criteria,errors=errors,limits=limits,steps=steps,actual_steps=len(times)-1,specification=s,
                reference_metadata=dict(panels=[2048,4096],duration_days=[coarse.duration,fine.duration]),raw=raw,
                scope='Dry cap-limited local A1 wetting with dynamic unsaturated K; no crossing, spatial coupling or physical validation',
                material_sha256=sha256(MATERIAL),exchange_sha256=sha256(EXCHANGE),template_sha256=sha256(TEMPLATE),adapter_sha256=sha256(__file__),renderer_sha256=sha256(Path(__file__).with_name('a1_crest_cap.py')),binary_sha256=sha256(BINARY),model_sha256=sha256(model))
