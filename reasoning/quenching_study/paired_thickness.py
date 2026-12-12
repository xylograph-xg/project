"""Different physical EML thicknesses in the quenched and reference PL measurements."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq, minimize_scalar

from .same_film import DETECT,REFERENCE,RUN,direct,field
from .thickness_field import Response,cosine_coefficients
from .thickness_optics import LENGTHS,RUN as PREVIOUS,diffusivity


class Pair:
    def __init__(self,L,w,delta,calibration,nodes):
        self.L=L
        q=np.unique(np.r_[np.linspace(L-w,L+w,nodes),np.clip([L-w+delta,L+w-delta],L-w,L+w)])
        lo=np.maximum(L-w,q-delta)
        hi=np.minimum(L+w,q+delta)
        # Include both possible extreme reference thicknesses at every quenched
        # thickness and check the reference baseline monotonicity across the box.
        self.q=np.repeat(q,2)
        self.r=np.stack((lo,hi),axis=1).ravel()
        lengths,ix=np.unique(np.r_[self.q,self.r],return_inverse=True)
        self.ixq,self.ixr=np.split(ix,2)
        self.response=Response(lengths,384)
        self.areas=self.response.spectra[:,0,0]*lengths
        self.calibration=calibration

    def evaluate(self,D):
        mod=self.response
        if np.isinf(D):
            prop=np.zeros_like(mod.wave_sq);prop[:,0]=1.
            h=1/mod.lengths
        else:
            prop=1/(1+D*mod.wave_sq)
            h=1/(np.sqrt(D)*np.tanh(mod.lengths/np.sqrt(D)))
        n0,h0,base=np.einsum('lcm,lm->cl',mod.spectra,prop)
        a=n0*h0/base
        if self.calibration=='absorbed':base=base/self.areas
        change=np.diff(base)
        if len(change) and not (min(change)>=-4e-13*max(base) or max(change)<=4e-13*max(base)):
            raise ArithmeticError("Reference baseline has an interior extremum")
        rho=base[self.ixq]/base[self.ixr]
        return rho,a[self.ixq],h[self.ixq]

    def inverse(self,D,y,e):
        rho,a,h=self.evaluate(D)
        def calc(target):
            denom=target+rho-1
            if min(denom)<=0:raise ArithmeticError("Needs an unbounded zero-loss branch")
            return rho*a/denom-h
        return np.array([min(calc(y+e)),max(calc(y-e))])

    def forecast(self,D,ulo,uhi):
        rho,a,h=self.evaluate(D)
        return [min(1-rho+rho*a/(uhi+h)),max(1-rho+rho*a/(ulo+h))]

    def witness(self,D,y,e,u):
        rho,a,h=self.evaluate(D)
        target=np.clip(1-rho+rho*a/(u+h),y-e,y+e)
        vals=1-rho+rho*a/(u+h)-target
        i=np.argmin(abs(vals))
        q,r,read=self.q[i],self.r[i],target[i]
        if abs(vals[i])>2e-10:
            ix=np.argmin(vals);jx=np.argmax(vals)
            def along(t):
                q=(1-t)*self.q[ix]+t*self.q[jx]
                r=(1-t)*self.r[ix]+t*self.r[jx]
                return q,r,self.direct_read(D,1/u,q,r)
            t=brentq(lambda t:along(t)[2]-y,0.,1.)
            q,r,read=along(t)
        verified=self.direct_read(D,1/u,q,r)
        if abs(verified-y)>e+3e-9:raise ArithmeticError((verified,y,e))
        return dict(Lq=q,Lref=r,S=1/u,observed=verified)

    def direct_read(self,D,S,q,r):
        qs,_,_=direct(q,REFERENCE,D,S)
        _,rr,_=direct(r,REFERENCE,D,S)
        if self.calibration=='absorbed':
            return 1-(qs/q)/(rr/r)
        g=[cosine_coefficients(field(L,REFERENCE),L,1)[0] for L in (q,r)]
        return 1-(qs*g[0])/(rr*g[1])


class Profile:
    def __init__(self,pairs,y,e):
        self.pairs,self.y,self.e=pairs,y,e
        self.intervals=lru_cache(maxsize=2048)(self._inverse)
    def _inverse(self,v):
        return np.array([f.inverse(diffusivity(v),target,self.e) for f,target in zip(self.pairs,self.y)])
    def margin(self,v,R):
        if v==0:return -1.
        low,high=self.intervals(v).T
        return min(high)-max(0,max(low))/R
    def ratio(self,D):
        low,high=self.intervals(D/(D+20)).T
        return None if min(high)<=0 else max(1.,max(low)/min(high))
    def ranges(self,R,n=222):
        xs=np.linspace(0,1,n+1)
        vs=[self.margin(x,R) for x in xs]
        roots=[brentq(lambda u:self.margin(u,R),a,b,xtol=2e-12)
               for a,b,f,g in zip(xs,xs[1:],vs,vs[1:]) if (f>0)!=(g>0)]
        bounds=[0.]+roots+[1.]
        return [[a,b] for a,b in zip(bounds,bounds[1:]) if self.margin((a+b)/2,R)>0]
    def predict(self,v,R):
        if len(self.y)!=2:raise ValueError("Only the first two films can predict the third")
        if self.margin(v,R)<-1e-9:return None
        low,high=self.intervals(v).T
        return self.pairs[2].forecast(diffusivity(v),max(0,max(low))/R,R*min(high))
    def predict_all(self,ranges,R):
        ends=[np.inf,-np.inf]
        for a,b in ranges:
            xs=np.unique(np.linspace(a,b,41))
            y=np.array([self.predict(x,R) for x in xs])
            for j,sgn in enumerate((1,-1)):
                vals=sgn*y[:,j]
                best=min(vals)
                for i in np.flatnonzero((vals[1:-1]<vals[:-2])&(vals[1:-1]<=vals[2:]))+1:
                    sol=minimize_scalar(lambda x:sgn*self.predict(x,R)[j],bounds=xs[[i-1,i+1]],method='bounded')
                    best=min(best,sol.fun)
                ends[j]=sgn*min(sgn*ends[j],best)
        return ends


def main():
    old=json.loads((PREVIOUS/'profiles.json').read_text())
    y=old['loss']
    cases=[]
    def geometry(delta,cal,n=29):
        return [Pair(L,.10,delta,cal,n) for L in LENGTHS]
    for cal in ('incident','absorbed'):
        for delta in (0.,.02,.05,.10,.20):
            for e in (0.,.001):
                ps=geometry(delta,cal)
                dev=Profile(ps,y[:2],e)
                train=[]
                for R in (1.,1.05,1.10):
                    bands=dev.ranges(R)
                    train.append(dict(R=R,ranges=bands,forecast=dev.predict_all(bands,R),D40=dev.predict(2/3,R)))
                final=Profile(ps,y,e)
                def encode(ranges):
                    return [[diffusivity(a),None if b==1 else diffusivity(b)] for a,b in ranges]
                for row in train:
                    row['development_D']=encode(row.pop('ranges'))
                    row['all_D']=encode(final.ranges(row['R']))
                cases.append(dict(calibration=cal,delta=delta,e=e,R40=final.ratio(40.),
                                  unbounded_S=encode(final.ranges(np.inf)),conditional=train))
    transition=[]
    for cal in ('incident','absorbed'):
        for e in (0.,.001):
            def margin(delta):
                return Profile(geometry(delta,cal),y,e).margin(2/3,1.)
            if margin(.2)<0:continue
            d=brentq(margin,0.,.2,xtol=1e-11)
            films=geometry(d,cal,67)
            model=Profile(films,y,e)
            low,hi=model.intervals(2/3).T
            v=(max(low)+min(hi))/2
            witness=[p.witness(40.,target,e,v) for p,target in zip(films,y)]
            transition.append(dict(calibration=cal,e=e,delta=d,witness=witness))
    main=dict(three_true_thicknesses_each_state='Independent film pairs, each within 0.10 nm of nominal; within-pair difference bounded by delta.',
              cases=cases,D40_shared_transition=transition)
    (RUN/'paired-thickness.json').write_text(json.dumps(main,indent=2,allow_nan=False)+'\n')
    print([(r['calibration'],r['delta'],r['R40']) for r in cases if r['e']==.001],transition)

if __name__=='__main__':
    main()
