"""Independent convex constrained backward Euler for positive saturated cap controls."""
import math


def quadratic_step(matrix,rhs,old,caps,active=()):
    """Primal-feasible working-set QP; upper bounds and outward reaction only."""
    import numpy as np
    a=np.asarray(matrix,dtype=float);b=np.asarray(rhs,dtype=float);x=np.asarray(old,dtype=float).copy();n=len(x)
    if a.shape!=(n,n) or b.shape!=(n,) or not np.all(np.isfinite(a)) or not np.all(np.isfinite(b)) or not np.all(np.isfinite(x)):raise ValueError('Finite square QP required.')
    if np.max(np.abs(a-a.T))>1e-11*max(1.,float(np.max(np.abs(a)))):raise ValueError('Symmetric reference Hessian required.')
    np.linalg.cholesky(a)
    working=set(active)
    if not working<=set(caps) or any(not 0<=i<n or not math.isfinite(v) for i,v in caps.items()):raise ValueError('Invalid upper bounds/working set.')
    if any(x[i]>v+1e-12 for i,v in caps.items()):raise ValueError('Feasible initial reference iterate required.')
    for i in working:x[i]=caps[i]
    for iteration in range(200):
        free=[i for i in range(n) if i not in working];direction=np.zeros(n);residual=b-a@x
        if free:direction[free]=np.linalg.solve(a[np.ix_(free,free)],residual[free])
        if np.max(np.abs(direction))<1e-14:
            bad=[i for i in working if residual[i]<-1e-11]
            if bad:working.remove(min(bad,key=lambda i:residual[i]));continue
            reaction=np.zeros(n)
            for i in working:reaction[i]=residual[i]
            kkt=max(float(np.max(np.abs(a@x+reaction-b))),max([max(-reaction[i],0.) for i in caps] or [0.]),max([max(x[i]-v,0.) for i,v in caps.items()] or [0.]))
            return x,reaction,working,dict(iterations=iteration+1,KKT=kkt)
        alpha=1.;blocker=None
        for i,cap in caps.items():
            if i not in working and direction[i]>0:
                trial=(cap-x[i])/direction[i]
                if trial<alpha:alpha=max(0.,trial);blocker=i
        x+=alpha*direction
        if blocker is not None:x[blocker]=caps[blocker];working.add(blocker)
    raise ValueError('Reference QP working-set budget exceeded; preserve artifacts.')


class CapReference:
    def __init__(self,stiffness,capacity,rain,caps,initial,duration,panels):
        import numpy as np
        self.s=np.asarray(stiffness);self.c=np.asarray(capacity);self.q=np.asarray(rain);self.caps=dict(caps);self.initial=np.asarray(initial);self.duration=duration;self.panels=panels;self.dt=duration/panels
        self.matrix=np.diag(self.c/self.dt)+self.s;self.values=[self.initial];self.reactions=[np.zeros(len(initial))];self.active=set();self.KKT=0.;self.maximum_iterations=0
        for _ in range(panels):
            v,e,self.active,review=quadratic_step(self.matrix,self.c*self.values[-1]/self.dt+self.q,self.values[-1],self.caps,self.active);self.values.append(v);self.reactions.append(e);self.KKT=max(self.KKT,review['KKT']);self.maximum_iterations=max(self.maximum_iterations,review['iterations'])

    def at(self,t):
        import numpy as np
        if not math.isfinite(t) or not 0<=t<=self.duration+1e-10:raise ValueError('Reference time outside scope.')
        t=min(t,self.duration);j=min(self.panels,int(t/self.dt));delta=t-j*self.dt
        if delta<=1e-16:return self.values[j].copy()
        a=np.diag(self.c/delta)+self.s;v,_,_,_=quadratic_step(a,self.c*self.values[j]/delta+self.q,self.values[j],self.caps)
        return v
