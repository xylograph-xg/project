"""Spectral ratios of paired Laplace-transformed PL deficits on one film."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.integrate import solve_bvp
from scipy.linalg import eigh_tridiagonal
from scipy.optimize import brentq, linprog, minimize_scalar

from .same_film import DETECT, REFERENCE, RUN, Film, field, intensity

PAIR=(REFERENCE,(473,60))
TRAIN=np.array([0.,2.])
HOLD=.5


@lru_cache(maxsize=2048)
def film(L):
    return Film(L,PAIR,modes=384)


def light(L,D,k,S,s):
    f=film(L)
    prop=1/(k+s+D*f.q2)
    baseline=f.overlap @ prop
    if S==0:
        return baseline
    a,h,_=f.coefficients(D,k+s)
    return baseline*(1-a/(1/S+h))


def shape_ratio(L,b):
    """b=(k+s)/D. n0 cancels its overall decay scale. Normalize each pump to unit mean."""
    f=film(L)
    if b==0:
        return 1.
    if np.isinf(b):
        # For the edge value use exact optical fields (no truncated Fourier series).
        return edge_ratio(L)
    n=f.generation @ (1/(1+f.q2/b))
    return n[1]/n[0]


@lru_cache(maxsize=2048)
def edge_ratio(L):
    from .thickness_field import cosine_coefficients
    g=[field(L,ch) for ch in PAIR]
    return np.prod([intensity(g[i],0)/cosine_coefficients(g[i],L,1)[0]
                    if i==1 else cosine_coefficients(g[i],L,1)[0]/intensity(g[i],0) for i in (0,1)])


def rate_from_ratio(L,q):
    # Increasing for this ordered pump pair, q(0)=1. Only finite roots are returned.
    if q<=1:
        return 0.
    if q>=shape_ratio(L,np.inf):
        return np.inf
    u=brentq(lambda u:shape_ratio(L,u/(1-u) if u<1 else np.inf)-q,0,1,xtol=1e-14)
    return u/(1-u)


def data_ratios(L,D,k,states,shifts):
    out=[]
    for s in shifts:
        a,b=(light(L,D,k,S,s) for S in states)
        delta=a-b
        out.append(delta[1]/delta[0])
    return np.array(out)


def interval(L, center, rel):
    # Observation model: measured center belongs to true ratio * [1-rel,1+rel].
    qlo,qhi=center/(1+rel),center/(1-rel)
    if qlo>edge_ratio(L) or qhi<1:
        return None
    return [rate_from_ratio(L,qlo),rate_from_ratio(L,qhi)]


def extrema_over_L(fun,L,w,n=11):
    grid=np.unique(np.linspace(L-w,L+w,n))
    values=np.array([fun(x) for x in grid])
    if np.any(~np.isfinite(values)):
        raise ValueError("Optical bounds reached a singular end; inspect explicitly")
    opt=[min(values[:,0]),max(values[:,1])]
    for i,sign in enumerate((1,-1)):
        y=sign*values[:,i]
        for j in np.flatnonzero((y[1:-1]<y[:-2])&(y[1:-1]<=y[2:]))+1:
            best=minimize_scalar(lambda x:sign*fun(x)[i],bounds=(grid[j-1],grid[j+1]),method='bounded')
            opt[i]=sign*min(sign*opt[i],best.fun)
    return opt


def infer_two(L, values, rel):
    boxes=[interval(L,q,rel) for q in values]
    if any(b is None for b in boxes):
        raise ValueError("Infeasible pump ratio")
    (v0,v1),(w0,w1)=boxes
    delta=TRAIN[1]-TRAIN[0]
    # Here TRAIN[0]=0. Enforce D>0 i.e. w>v.
    if w1<=v0:
        raise ValueError("No positive inverse diffusivity")
    inverse_D=[max(0.,(w0-v1)/delta),(w1-v0)/delta]
    # Positive (b0,b2) in their boxes, subject to b2>=b0.
    corners=[(v,w) for v in (v0,v1) for w in (w0,w1) if w>=v]
    for z in (max(v0,w0),min(v1,w1)):
        if v0<=z<=v1 and w0<=z<=w1:
            corners.append((z,z))
    pred=[shape_ratio(L,v+(w-v)*HOLD/delta) for v,w in corners]
    kval=[delta*v/(w-v) if w>v else np.inf for v,w in corners]
    return {"inverse_D":inverse_D,"k":[min(kval),max(kval)],"pred":[min(pred),max(pred)]}


def error_D40(L,obs,shifts):
    def cost(k):
        calc=np.array([shape_ratio(L,(k+s)/40) for s in shifts])
        return max(abs(obs/calc-1))
    fit=minimize_scalar(cost,bounds=(.001,8.),method="bounded",options={"xatol":1e-13})
    return fit.fun,fit.x


def logratio_cov(L,D,k,states,shifts):
    """Covariance of log ratios, per one expected photon in unquenched baseline pump 1."""
    unit=light(L,D,k,0.,0.)[0]
    delta=np.array([(light(L,D,k,states[0],s)-light(L,D,k,states[1],s))/unit for s in shifts])
    cov=np.zeros((len(shifts),len(shifts)))
    for i,s in enumerate(shifts):
        for j,t in enumerate(shifts):
            shot=sum(light(L,D,k,S,s+t)/unit for S in states)
            cov[i,j]=sum(shot/(delta[i]*delta[j]))
    return cov


def precision(L,D,k,states,shifts):
    cov=logratio_cov(L,D,k,states,shifts)
    dh=1e-5
    def logratios(D,k):
        return np.log([shape_ratio(L,(k+s)/D) for s in shifts])
    jac=np.column_stack([(logratios(D*np.exp(dh),k)-logratios(D*np.exp(-dh),k))/(2*dh),
                         (logratios(D,k*np.exp(dh))-logratios(D,k*np.exp(-dh)))/(2*dh)])
    state_cov=np.linalg.inv(jac.T @ np.linalg.solve(cov,jac))
    return dict(cov_logratio_per_N=cov.tolist(),cov_logD_logk_per_N=state_cov.tolist(),
                baseline_photons_for_log2_halfwidth=state_cov[0,0]*(1.96/np.log(2))**2)


def time_domain(L,D,k,states,shifts,n):
    """Independent FV heat semigroup, integrated over a finite acquisition window."""
    dx=L/n
    z=(np.arange(n)+.5)*dx
    g=np.array([intensity(field(L,ch),z) for ch in PAIR])
    g/=g.mean(axis=1)[:,None]
    c=intensity(field(L,DETECT),z)
    # Piecewise rectangular gates with exponential sums integrated exactly per mode.
    integrals=[]
    for S in states:
        diag=np.full(n,k+2*D/dx**2)
        diag[[0,-1]]-=D/dx**2
        diag[0]+=(S/(1+S*dx/(2*D)))/dx
        lam,U=eigh_tridiagonal(diag,np.full(n-1,-D/dx**2))
        scale=(g@U)*(c@U)*dx
        integrals.append([scale @ (-np.expm1(-(lam+s)*30)/(lam+s)) for s in shifts])
    delta=np.subtract(*integrals)
    return delta[:,1]/delta[:,0]


def main():
    L,D,k=15.,20.,1.
    states=(0.,5.)
    observations=data_ratios(L,D,k,states,TRAIN)
    both_states=data_ratios(L,D,k,(2.,7.),TRAIN)
    np.testing.assert_allclose(both_states,observations,atol=1e-12)
    all_shifts=np.r_[TRAIN,HOLD]
    numerical=time_domain(L,D,k,states,all_shifts,400)
    verified=data_ratios(L,D,k,states,all_shifts)
    np.testing.assert_allclose(numerical,verified,atol=1e-5,rtol=0)
    cases=[]
    for w in (0.,.1):
        for e in (0.,.001,.0025,.005,.01):
            def property_at(lab):
                d=infer_two(lab,observations,e)
                return d
            ranges={key:extrema_over_L(lambda x:property_at(x)[key],L,w)
                    for key in ("inverse_D","k","pred")}
            inv=ranges.pop("inverse_D")
            ranges["D"]=[1/inv[1],1/inv[0] if inv[0]>0 else None]
            cases.append(dict(halfwidth=w,relative_error=e,**ranges))
    held=data_ratios(L,D,k,states,[HOLD])[0]
    critical=[]
    for w in (0.,.1):
        for include in (False,True):
            s=np.r_[TRAIN,HOLD] if include else TRAIN
            obs=np.r_[observations,held] if include else observations
            best=minimize_scalar(lambda ell:error_D40(ell,obs,s)[0],bounds=(L-w,L+w),
                                 method='bounded') if w else None
            options=[(error_D40(ell,obs,s)[0],ell) for ell in (L-w,L+w)]
            if best: options.append((best.fun,best.x))
            e,ell=min(options)
            critical.append(dict(width=w,with_holdout=include,relative_error=e,
                                 alternative_length=ell,alternative_k=error_D40(ell,obs,s)[1]))
    order=np.array([0.,.5,2.])
    p=precision(L,D,k,states,TRAIN)
    gates={str(s):precision(L,D,k,states,[0.,s])["baseline_photons_for_log2_halfwidth"]
           for s in (.1,.25,.5,1.,1.5,2.,3.,5.,8.)}
    output=dict(calibration=observations.tolist(),heldout=held,numerical_FV=numerical.tolist(),
                cases=cases,critical=critical,precision=p,photon_design=gates,
                covariance_three=logratio_cov(L,D,k,states,order).tolist(),
                two_nonzero_state_precision=precision(L,D,k,(2.,7.),TRAIN))
    (RUN/"pulse-ratio.json").write_text(json.dumps(output,indent=2,allow_nan=False)+"\n")
    print("ratios",observations,held,"D ranges",[(c['halfwidth'],c['relative_error'],c['D']) for c in cases])
    print("critical",critical,"photon budget",gates)

if __name__=="__main__":
    main()
