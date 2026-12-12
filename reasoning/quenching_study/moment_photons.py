"""Count and time sums of four paired PL transients, with finite-window and Poisson checks."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import json

import numpy as np
from scipy.linalg import eigh_tridiagonal

from .pulse_ratio import DETECT, PAIR, RUN, edge_ratio, film, rate_from_ratio, shape_ratio
from .same_film import field, intensity


def derivative(L,b,order=1):
    model=film(L)
    q=model.q2[1:]
    co=model.generation[:,1:]
    n=1+co @ (b/(b+q))
    d1=co @ (q/(b+q)**2)
    logd=d1/n
    if order==1:
        return logd[1]-logd[0]
    d2=co @ (-2*q/(b+q)**3)
    logdd=d2/n-logd**2
    return logdd[1]-logdd[0]


def estimate(L,ratio,diff):
    b=rate_from_ratio(L,ratio)
    if not (0<b<np.inf and diff>0):
        return [None,None]
    D=derivative(L,b)/diff
    return [D,D*b]


def space_modes(L,D,k,S,grid,detector):
    dx=L/grid
    z=(np.arange(grid)+.5)*dx
    gen=np.array([intensity(field(L,ch),z) for ch in PAIR])
    gen/=gen.mean(axis=1)[:,None]
    c=intensity(field(L,detector),z)
    diag=np.full(grid,k+2*D/dx**2)
    diag[[0,-1]]-=D/dx**2
    diag[0]+=S/(1+S*dx/(2*D))/dx
    eigen,v=eigh_tridiagonal(diag,np.full(grid-1,-D/dx**2))
    return eigen,(gen@v)*(c@v)*dx


def first_moments(eigen,weights,T):
    # integral of t^j e^(-lambda*t), j=0,1,2.
    from scipy.special import gammainc
    return np.stack([weights @ (factor*gammainc(m+1,eigen*T)/eigen**(m+1))
                     for m,factor in enumerate((1,1,2))],axis=-1)


def moments_at(L,D,k,states,T,grid=200,detector=DETECT):
    raw=np.array([first_moments(*space_modes(L,D,k,S,grid,detector),T) for S in states])
    return raw


def observables(raw):
    delta=raw[0]-raw[1]
    ratio=delta[1,0]/delta[0,0]
    centroid_diff=delta[0,1]/delta[0,0]-delta[1,1]/delta[1,0]
    return ratio,centroid_diff


def error_budget(L,raw):
    # raw is per one expected count in state-a, channel 1, including acquisition window.
    raw=raw/raw[0,0,0]
    ratio,dt=observables(raw)
    delta=raw[0]-raw[1]
    sums=raw.sum(axis=0)
    cov=np.zeros((2,2))
    for j in (0,1):
        n,t=delta[j,:2]
        # Rows are log ratio, time difference. Their signs are opposite in each beam.
        jac=np.array([[-1/n,0],[-t/n**2,1/n]]) * (1 if j==0 else -1)
        moment_cov=np.array([[sums[j,0],sums[j,1]],[sums[j,1],sums[j,2]]])
        cov+=jac @ moment_cov @ jac.T
    b=rate_from_ratio(L,ratio)
    d1,d2=derivative(L,b,1),derivative(L,b,2)
    # log D = log(d log F/db) - log(dt), db/d log Q=1/d1
    jac=np.array([[d2/d1**2,-1/dt], [d2/d1**2+1/(b*d1),-1/dt]])
    propagated=jac@cov@jac.T
    return dict(observable_cov_per_N=cov.tolist(),log_parameters_cov_per_N=propagated.tolist(),
                counts_for_log2_halfwidth=propagated[0,0]*(1.959964/np.log(2))**2)


def histogram(L,D,k,states,T,dt,grid=200,detector=DETECT):
    edges=np.linspace(0,T,round(T/dt)+1)
    raw=[]
    for S in states:
        lam,co=space_modes(L,D,k,S,grid,detector)
        integ=np.exp(-lam[:,None]*edges[:-1])*(-np.expm1(-lam*(edges[1]-edges[0]))/lam)[:,None]
        raw.append(co@integ)
    raw=np.array(raw)
    if raw.min()<-1e-14:
        raise ArithmeticError("Negative simulated photon count")
    return (edges[:-1]+edges[1:])/2,np.maximum(raw,0)


def bootstrap(L,states,N,replicates,seed,window=20.,dt=.02):
    times,expect=histogram(L,20.,1.,states,window,dt)
    mu=N*expect/expect[0,0].sum()
    rng=np.random.default_rng(seed)
    estimated=[]
    # Invert the noiseless ratio on a monotone grid, vectorized across replicates.
    rates=np.geomspace(1e-5,5,4096)
    qs=np.array([shape_ratio(L,b) for b in rates])
    d1=np.array([derivative(L,b) for b in rates])
    for start in range(0,replicates,32):
        h=rng.poisson(mu,size=(min(32,replicates-start),*mu.shape))
        diff=h[:,0]-h[:,1]
        n=diff.sum(axis=-1)
        weighted=diff@times
        with np.errstate(divide="ignore",invalid="ignore"):
            q=n[:,1]/n[:,0]
            td=weighted[:,0]/n[:,0]-weighted[:,1]/n[:,1]
            b=np.interp(q,qs,rates,left=np.nan,right=np.nan)
            D=np.interp(q,qs,d1,left=np.nan,right=np.nan)/td
        good=(td>0)&(n>0).all(axis=1)&np.isfinite(b)
        estimated.extend(np.column_stack([np.where(good,D,np.nan),np.where(good,D*b,np.nan)]))
    values=np.array(estimated)
    ok=np.isfinite(values[:,0])
    def count(condition):
        p=np.mean(condition)
        return [float(p),float(np.sqrt(p*(1-p)/len(condition)))]
    return dict(N=N,replicates=replicates,seed=seed,finite_fraction=count(ok),
                fraction_within_factor_two=count(ok&(values[:,0]>10)&(values[:,0]<40)),
                conditional_quantiles=np.quantile(values[ok],[.025,.5,.975],axis=0).tolist())


def main(replicates):
    windows=[]
    for L in (10.,15.):
        for states,det in [((0.,5.),DETECT),((2.,7.),DETECT),((0.,5.),(540,60))]:
            for T in (4.,8.,12.,20.,40.):
                raw=moments_at(L,20.,1.,states,T,detector=det)
                q,td=observables(raw)
                est=estimate(L,q,td)
                if T==40.:
                    np.testing.assert_allclose(est,[20,1],rtol=2e-3)
                windows.append(dict(length=L,states=states,detector=det,T=T,ratio=q,
                                    time_difference_us=td,estimate=est,
                                    shot=error_budget(L,raw)))
    ref=next(x for x in windows if x['length']==15. and x['states']==(0.,5.) and x["T"]==40. and x['detector']==DETECT)
    analytic_dt=derivative(15.,.05)/20.
    np.testing.assert_allclose(analytic_dt,ref['time_difference_us'],rtol=1e-4)
    stress=[]
    for N in (1_000_000,2_000_000,5_000_000,10_000_000,30_000_000):
        stress.append(bootstrap(15.,(0.,5.),N,replicates,20261201+N))
    out=dict(windows=windows,monte_carlo=stress,nominal_difference_us=analytic_dt,
             absolute_relative_timing_shift_to_double_D_us=analytic_dt/2)
    tag="moment-photons.json" if replicates==1600 else f"moment-photons-{replicates}.json"
    (RUN/tag).write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    print("D and k",ref["estimate"],"time difference",analytic_dt,
          "N",ref["shot"]["counts_for_log2_halfwidth"],"coverage",[(z['N'],z['fraction_within_factor_two']) for z in stress])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replicates",type=int,default=1600)
    main(parser.parse_args().replicates)
