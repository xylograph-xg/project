"""Profile references, film thickness and interface speeds for the two raw PL series."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq,minimize_scalar
from scipy.special import roots_legendre

from .same_film import RUN,intensity
from .scully_optics import optics

QUAD,WG=roots_legendre(64)
TGRID=np.linspace(0.,1.,97)


class Series:
    def __init__(self,points,model,width,n=9):
        self.L=np.stack([np.linspace(r['thickness_nm']-width,r['thickness_nm']+width,n) for r in points])
        self.y=np.array([r['PL_millions'] for r in points])
        self.ids=np.array([r['id'] for r in points])
        self.glass=np.array([r['substrate']=='glass' for r in points])
        self.L=self.L.clip(.01)
        self.z=self.L[:,:,None]*(1+QUAD)/2
        self.weights=WG*self.L[:,:,None]/2
        if model=='optical':
            self.weights=self.weights.copy()
            for i,lengths in enumerate(self.L):
                for j,L in enumerate(lengths):
                    wave=optics(L,0. if self.glass[i] else 5.,0.)[:3]
                    self.weights[i,j]*=intensity(wave,self.z[i,j])
        self.B=self.weights.sum(axis=-1)
    @lru_cache(maxsize=600)
    def coefficients(self,ell):
        if ell==0:return np.zeros_like(self.B),np.zeros_like(self.B)
        if np.isinf(ell):return np.ones_like(self.B),self.L
        weight=(np.exp(-self.z/ell)+np.exp(-(2*self.L[:,:,None]-self.z)/ell))/(1+np.exp(-2*self.L[:,:,None]/ell))
        return (self.weights*weight).sum(axis=-1)/self.B,ell*np.tanh(self.L/ell)
    def range(self,ell,R,t):
        cap,h=self.coefficients(ell)
        cap=cap*(~self.glass[:,None])
        t=np.atleast_1d(t)[:,None,None]
        def factor(q):
            num=10*(1-t)
            den=num+h*q*t
            return 1-cap*np.divide(num,den,out=np.zeros_like(den),where=den>0)
        if np.isinf(R):return np.broadcast_to((self.B*(1-cap)).min(axis=1),(len(t),len(cap))),np.broadcast_to(self.B.max(axis=1),(len(t),len(cap)))
        return (self.B*factor(1.)).min(axis=2),(self.B*factor(R)).max(axis=2)

    def reference_range(self,rel,floor):
        lo=np.max((self.y[self.glass]*(1-rel)-floor)/self.B[self.glass].max(axis=1))
        hi=np.min((self.y[self.glass]*(1+rel)+floor)/self.B[self.glass].min(axis=1))
        return lo,hi


class Fit:
    def __init__(self,training,rel,floor,R):
        self.dev,self.rel,self.floor,self.R=training,rel,floor,R
    def mrange(self,ell,t):
        small,big=self.dev.range(ell,self.R,t)
        lower=np.max((self.dev.y*(1-self.rel)-self.floor)/np.maximum(big,1e-100),axis=1)
        upper=np.min((self.dev.y*(1+self.rel)+self.floor)/np.maximum(small,1e-100),axis=1)
        return np.maximum(lower,0),upper
    def gap(self,ell,t):
        low,high=self.mrange(ell,t)
        return low-high
    @lru_cache(maxsize=1024)
    def score(self,x):
        ell=10*x/(1-x) if x<1 else np.inf
        if self.R is None:raise ValueError("Represent unrestricted R by infinity")
        t=TGRID if not np.isinf(self.R) else np.array([0.])
        vals=self.gap(ell,t)
        score=min(vals)
        for i in np.flatnonzero((vals[1:-1]<vals[:-2])&(vals[1:-1]<=vals[2:]))+1:
            opt=minimize_scalar(lambda v:self.gap(ell,v)[0],bounds=t[[i-1,i+1]],method='bounded')
            score=min(score,opt.fun)
        return score
    def intervals(self):
        x=np.linspace(0,1,241)
        val=[self.score(v) for v in x]
        roots=[brentq(self.score,a,b,xtol=1e-11) for a,b,f,g in zip(x,x[1:],val,val[1:]) if (f<=0)!=(g<=0)]
        edges=[0.]+roots+[1.]
        return [[a,b] for a,b in zip(edges,edges[1:]) if self.score((a+b)/2)<=0]
    def forecast(self,pieces,held):
        # Descriptive sampled bands; absolute PL never enters from the held-out records.
        low=np.full(len(held.ids),np.inf);high=-low
        for a,b in pieces:
            for x in np.linspace(a,b,181):
                ell=10*x/(1-x) if x<1 else np.inf
                t=np.linspace(0,1,513) if np.isfinite(self.R) else np.array([0.])
                ml,mh=self.mrange(ell,t)
                ok=ml<=mh
                if not ok.any():continue
                f0,f1=held.range(ell,self.R,t[ok])
                low=np.minimum(low,(ml[ok,None]*f0).min(axis=0))
                high=np.maximum(high,(mh[ok,None]*f1).max(axis=0))
        return np.stack((low,high),axis=1).tolist() if pieces else []


def encoded(bands):
    return [[10*a/(1-a),None if b==1 else 10*b/(1-b)] for a,b in bands]


def main():
    points=[r for r in json.loads((RUN/'scully-points.json').read_bytes())['points'] if r['use']]
    dev=[r for r in points if r['role']=='endpoint'];held=[r for r in points if r['role']=='holdout']
    rows=[];glass=[]
    for model in ('uniform','optical'):
        # Remove response labels before predicting the validation films.
        hidden=[dict(r,PL_millions=0.) for r in held]
        train=Series(dev,model,.55);val=Series(hidden,model,.55);all_data=Series(points,model,.55)
        for name,series in [('endpoint',train),('all',all_data)]:
            def gap(rel):
                lo,hi=series.reference_range(rel,.10)
                return lo-hi
            minrel=brentq(gap,0.,.5) if gap(0)>0 else 0.
            glass.append(dict(model=model,subset=name,min_relative_at_fixed_floor=minrel,
                 interval_at_5percent=list(series.reference_range(.05,.1))))
        for rel in (0.,.05,.10,.20,.30):
            for R in (1.,1.1,np.inf):
                fit=Fit(train,rel,.1,R)
                tr=fit.intervals()
                band=fit.forecast(tr,val)
                test=Fit(all_data,rel,.1,R)
                rows.append(dict(model=model,relative=rel,floor=.1,R=None if np.isinf(R) else R,
                    training_ell=encoded(tr),heldout_ids=val.ids.tolist(),heldout_forecast=band,
                    heldout_pass=[lo<=r['PL_millions']*(1+rel)+.1 and hi>=r['PL_millions']*(1-rel)-.1
                                  for (lo,hi),r in zip(band,held)],joint_ell=encoded(test.intervals())))
    (RUN/'scully-holdout.json').write_text(json.dumps(dict(development_ids=[r['id'] for r in dev],
       glass=glass,cases=rows,units='PL axis in millions of arbitrary units, ell and L in nm. Graphical width sensitivity is deterministic, not a confidence interval. Forecast ranges use a finite internal grid.'),
       indent=2,allow_nan=False)+'\n')
    print(glass)
    print([(r['model'],r['relative'],r['training_ell'],r['joint_ell']) for r in rows if r['R']==1.])

if __name__=='__main__':
    main()
