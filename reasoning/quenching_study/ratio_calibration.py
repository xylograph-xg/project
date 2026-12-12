"""Profile shared fluence/timing offsets and optical thicknesses for a fixed rival D."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.optimize import differential_evolution, linprog, minimize_scalar

from quenching_bounds import ETL
from .pulse_ratio import PAIR, TRAIN, data_ratios, logratio_cov
from .same_film import DETECT, RUN, field, minimum_error
from .thickness_field import cosine_coefficients

SHIFTS=np.array([0.,.5,2.])
UNSEEN=np.array([.1,1.,3.])


class Geometry:
    def __init__(self,L,etl):
        self.L=L
        self.wave=(np.arange(160)*np.pi/L)**2
        def norm(ch):
            a=cosine_coefficients(field(L,ch,etl),L,len(self.wave))
            return a/a[0]
        self.g=np.stack([norm(ch) for ch in PAIR])
        self.c=norm(DETECT)

    def response(self,D,k,shifts):
        return 1/(D*self.wave[:,None]+k+np.atleast_1d(shifts))

    def log_ratio(self,D,k,shifts):
        n=self.g @ self.response(D,k,shifts)
        return np.log(n[1]/n[0])

    def steady(self,D,k=1.):
        prop=self.response(D,k,0.)[:,0]
        baseline=self.g @ (self.c*prop*np.r_[1.,np.full(len(prop)-1,.5)])*self.L
        a=(self.g@prop)*(self.c@prop)/baseline
        h=1/(np.sqrt(k*D)*np.tanh(self.L*np.sqrt(k/D)))
        return a,h


def deviations(shape,target,shifts,loggain,delay):
    # Log measurement = log prediction + loggain - s*delay. Both offsets are shared.
    y=target-shape
    mat=np.c_[np.ones(len(y)),-shifts]
    limits=[(-x,x) if x is not None else (None,None) for x in (loggain,delay)]
    result=linprog([0,0,1],A_ub=np.vstack([np.c_[mat,-np.ones(len(y))],
                                           np.c_[-mat,-np.ones(len(y))]]),
                   b_ub=np.r_[y,-y],bounds=limits+[(0,None)],method="highs")
    if not result.success:
        raise ArithmeticError(result.message)
    return result.fun,result.x[:2]


def fixed_rival(geom,shifts,y,loggain,delay):
    def fit(k):
        pred=geom.log_ratio(40.,k,shifts)
        return deviations(pred,y,shifts,loggain,delay)
    # Search local branches and endpoint limits in the stated positive k domain.
    ks=np.geomspace(.02,100.,49)
    costs=np.array([fit(k)[0] for k in ks])
    opts=[(costs[0],ks[0]),(costs[-1],ks[-1])]
    for j in np.flatnonzero((costs[1:-1]<=costs[:-2])&(costs[1:-1]<costs[2:]))+1:
        res=minimize_scalar(lambda k:fit(k)[0],bounds=(ks[j-1],ks[j+1]),
                            method="bounded",options={"xatol":1e-11})
        opts.append((res.fun,res.x))
    _,k=min(opts)
    err,(a,delta)=fit(k)
    return dict(log_error=err,k=k,gain=np.exp(a),delay_us=delta)


def optics_sensitivity(L):
    base=Geometry(L,ETL[0])
    a0,h0=base.steady(20.)
    y=a0/(.2+h0)
    target=base.log_ratio(20.,1.,TRAIN)
    def read(p,mode):
        ell,etl=p[:2]
        g=Geometry(ell,etl)
        if mode=="dc_free_drift":
            a,h=g.steady(40.)
            speeds=1/(a/y-h)
            if np.min(speeds)<=0:
                return np.inf
            return max(speeds)/min(speeds)-1
        if mode=="dc_loss_error":
            a,h=g.steady(40.)
            return minimum_error(a,h,y)[0]
        return max(abs(target-g.log_ratio(40.,p[2],TRAIN)))
    out=[]
    for mode in ("dc_free_drift","dc_loss_error","two_shift_log_error"):
        for E in (0.,1.):
            bounds=[(L-.1,L+.1),(ETL[0]-E,ETL[0]+E)]
            if mode=="two_shift_log_error":bounds.append((.1,10.))
            fit=differential_evolution(read,bounds,args=(mode,),rng=np.random.default_rng(2844),
                                       popsize=8,tol=1e-8,maxiter=180,polish=True,workers=1)
            out.append(dict(mode=mode,etl_halfwidth=E,cost=fit.fun,parameters=fit.x.tolist()))
    return out


def main():
    g=Geometry(15.,ETL[0])
    y=g.log_ratio(20.,1.,SHIFTS)
    yh=g.log_ratio(20.,1.,UNSEEN)
    rows=[]
    all_s=np.sort(np.r_[SHIFTS,UNSEEN])
    for a,delta in [(0.,0.),(.005,.005),(.01,.010),(.02,.025),(None,0.),(0.,None),(None,None)]:
        row=fixed_rival(g,SHIFTS,y,a,delta)
        pred=g.log_ratio(40.,row["k"],UNSEEN)+np.log(row["gain"])-UNSEEN*row["delay_us"]
        row.update(loggain_bound=a,delay_bound_us=delta,heldout_log_residual=(pred-yh).tolist(),
                   combined=fixed_rival(g,all_s,g.log_ratio(20.,1.,all_s),a,delta))
        rows.append(row)
    clock=logratio_cov(15.,20.,1.,(0.,5.),all_s)
    # Joint GLS design. Profile all free calibration directions, retaining the correlations.
    def pred(logD,logk):
        return g.log_ratio(np.exp(logD),np.exp(logk),all_s)
    eps=1e-5
    base=np.log([20.,1.])
    jac=np.stack([(pred(*(base+eps*d))-pred(*(base-eps*d)))/(2*eps) for d in np.eye(2)],axis=1)
    precision=[]
    for extras in ([],[np.ones(len(all_s))],[-all_s],[np.ones(len(all_s)),-all_s]):
        design=np.column_stack([jac,*extras])
        info=design.T @ np.linalg.solve(clock,design)
        inv=np.linalg.inv(info)
        precision.append(dict(n_extra=len(extras),design=design.tolist(),
                              counts_95_half_log2=inv[0,0]*(1.96/np.log(2))**2))
    result=dict(calibration=rows,geometry=optics_sensitivity(15.),information=precision,
                tested_s=SHIFTS.tolist(),heldout_s=UNSEEN.tolist(),k_search_per_us=[.02,100.])
    (RUN/'calibration-errors.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print([(r['log_error'],r['gain'],r['delay_us'],r['k']) for r in rows])
    print(result["geometry"],[p["counts_95_half_log2"] for p in precision])

if __name__=="__main__":
    main()
