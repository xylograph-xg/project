"""Finite-count testing of the Laplace-ratio curves, including shared calibration nuisances."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.linalg import null_space,solve_triangular
from scipy.optimize import minimize_scalar

from .moment_photons import histogram
from .pulse_ratio import logratio_cov
from .ratio_calibration import Geometry
from .same_film import RUN
from .same_film_lateral import atomic_json

SHIFTS=np.array([0.,.1,.5,1.,2.,3.])
L=15.
SOURCES=(0.,5.)


class Curves:
    def __init__(self,mode):
        self.mode=mode
        self.g=Geometry(L,58.7)
        cov=logratio_cov(L,20.,1.,SOURCES,SHIFTS)
        W=solve_triangular(np.linalg.cholesky(cov),np.eye(len(cov)),lower=True)
        cols={"fixed":0,"gain":1,"both":2}[mode]
        design=np.column_stack([np.ones(len(SHIFTS)),-SHIFTS])[:,:cols]
        self.W=W
        self.design=design
        self.transform=null_space((W@design).T).T@W if cols else W
        ks=np.geomspace(.05,20.,1201)
        self.curves={}
        for D in (20.,40.):
            points=np.array([self.transform@self.g.log_ratio(D,k,SHIFTS) for k in ks])
            self.curves[D]=(points[:-1],np.diff(points,axis=0))

    def score(self,logQ):
        projected=logQ@self.transform.T
        distances=[]
        for D in (20.,40.):
            starts,seg=self.curves[D]
            residual=projected[:,None,:]-starts
            weight=np.clip(np.einsum('rkd,kd->rk',residual,seg)/np.sum(seg**2,axis=1),0,1)
            distances.append(np.min(np.sum((residual-weight[:,:,None]*seg)**2,axis=-1),axis=1))
        return distances[1]-distances[0]

    def rival(self):
        truth=self.g.log_ratio(20.,1.,SHIFTS)
        def residual(k):return truth-self.g.log_ratio(40.,k,SHIFTS)
        def cost(k):return np.linalg.norm(self.transform@residual(k))**2
        ks=np.geomspace(.05,20.,121)
        costs=np.array([cost(k) for k in ks])
        candidates=[(costs[0],ks[0]),(costs[-1],ks[-1])]
        for j in np.flatnonzero((costs[1:-1]<costs[:-2])&(costs[1:-1]<=costs[2:]))+1:
            opt=minimize_scalar(cost,bounds=(ks[j-1],ks[j+1]),method='bounded',options={'xatol':1e-12})
            candidates.append((opt.fun,opt.x))
        distance,k=min(candidates)
        par=np.zeros(2)
        cols=self.design.shape[1]
        if cols:par[:cols]=np.linalg.lstsq(self.W@self.design,self.W@residual(k),rcond=None)[0]
        a,h=self.g.steady(20.)
        d=a[0]/(.2+h)
        a,h=self.g.steady(40.,k)
        inverse=a[0]/d-h
        if inverse<=0:raise ValueError("Rival lacks capacity")
        return dict(D=40.,k=k,S=1/inverse,gain=np.exp(par[0]),delay=par[1],whitened_sq=distance)


def distribution(params):
    t,expect=histogram(L,params['D'],params['k'],(0.,params['S']),20.,.01,grid=300)
    expect/=expect[0,0].sum()
    expect[:,1]*=params['gain']
    weights=np.exp(-t[:,None]*SHIFTS)
    factor=np.exp(-params['delay']*SHIFTS)
    return expect,weights,factor


def simulate(curves,raw,N,repeats,seed):
    expect,weights,factor=raw
    rng=np.random.default_rng(seed)
    out=[]
    for i in range(0,repeats,24):
        counts=rng.poisson(N*expect,size=(min(24,repeats-i),*expect.shape))
        delta=(counts[:,0]-counts[:,1])@weights
        if delta.min()<=0:raise ValueError("Nonpositive noisy deficit")
        q=delta[:,1]/delta[:,0]*factor
        out.extend(curves.score(np.log(q)))
    return np.array(out)


def binomial(x):
    n=len(x)
    p=np.mean(x);z=1.959964
    half=z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    mid=(p+z*z/(2*n))/(1+z*z/n)
    return dict(n=n,events=int(sum(x)),fraction=p,Wilson95=[max(0.,mid-half),min(1.,mid+half)])


def main():
    truth=dict(D=20.,k=1.,S=5.,gain=1.,delay=0.)
    raw=distribution(truth)
    cases=[]
    for idx,mode in enumerate(("fixed","gain","both")):
        curves=Curves(mode)
        alt=curves.rival()
        alt_raw=distribution(alt)
        row=dict(calibration=mode,rival=alt,budgets=[])
        for j,N in enumerate((500_000,2_000_000,10_000_000,50_000_000)):
            seed=20261201+100*idx+5*j
            threshold=np.quantile(simulate(curves,alt_raw,N,1600,seed),.95)
            false=simulate(curves,alt_raw,N,1600,seed+1)
            power=simulate(curves,raw,N,1600,seed+2)
            row['budgets'].append(dict(N=N,seed=seed,threshold=threshold,
                                      false_rejection=binomial(false>threshold),power=binomial(power>threshold)))
        cases.append(row)
        atomic_json(RUN/'ratio-power.json',dict(shifts=SHIFTS.tolist(),cases=cases))
        print(mode,alt,[(z["N"],z["power"]["fraction"]) for z in row["budgets"]],flush=True)

if __name__=="__main__":
    main()
