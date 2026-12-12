"""Infer a lower bound on unresolved variation from ordinary optical pulse moments."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog

from quenching_bounds import ETL, optical_constants, pump
from .lateral_sheet import OUT, depth_inputs, point_sheet, solve_1d, solve_3d
from .lateral_probes import moment_bound


def pulse_data(nx,nz,holes,seed,diffusion,s):
    box,q=point_sheet(nx,nz,holes,seed)
    z,k0,c,_=depth_inputs(nz)
    rate=k0[:,None,None]+q
    args=(10/nz, box/nx, diffusion, s)
    h,rh=solve_3d(rate,c,*args)
    w,rw=solve_3d(rate,h,*args)
    havg=h.mean(axis=(1,2))
    wavg=w.mean(axis=(1,2))
    t=np.mean(c*wavg)
    np.testing.assert_allclose(t,np.mean(h*h),rtol=2e-10)
    return dict(hbar=havg.tolist(),wbar=wavg.tolist(),T=t,
                true_V=t-np.mean(havg**2),s=s,residual=[rh,rw])


def readouts(data,names,steady_error,moment_error,profile_error=0.):
    # steady_error and moment_error refer to fractions of each own unquenched reference,
    # after uncertainty in the ratio has been propagated. Profile envelopes may differ by z.
    havg,wavg=np.array(data["hbar"]),np.array(data["wbar"])
    nz=len(havg)
    z,k0,c,_=depth_inputs(nz)
    green=solve_1d(k0,np.eye(nz),10/nz,data["s"])
    h0=green@c
    w0=green@h0
    nk=optical_constants()
    probes=np.array([c if tag=="matched" else pump(nk[int(tag.split('/')[0])],
                     *map(int,tag.split('/')),ETL[0],z) for tag in names])
    ph=probes/(probes@h0)[:,None]
    pw=probes/(probes@w0)[:,None]
    sh=ph@havg
    sw=pw@wavg
    # Model uncertainty in normalized profiles: for relative ±u errors before normalization,
    # the true normalized response differs by at most the range of intensity ratios below.
    factor=(1+profile_error)/(1-profile_error)
    s_lo=(sh-steady_error)/factor
    s_hi=(sh+steady_error)*factor
    t_lo=(sw-moment_error)/factor
    t_hi=(sw+moment_error)*factor
    # With u>0 the normalized loss intervals are generally asymmetric. For the independent
    # maximum on ||hbar||² take the enclosing common symmetric error (conservative).
    enlarged=max(np.max(sh-s_lo),np.max(s_hi-sh))
    prior=moment_bound(data,names,enlarged)
    n_p=len(probes)
    # x=c-A*h >=0, y=h-A*w >=0 (averaged equations), so
    # h=h0-Gx and w=w0-G²x-Gy. Upper bounds on x,y from positivity and the strict Green matrix.
    # Row scaling puts the variables in units of the deficit of the first readout.
    g=green/(ph[0]@green)
    k=green/(pw[0]@green)
    gg=green@g
    fh=np.c_[ph@g, np.zeros((n_p,nz))]
    fw=np.c_[pw@gg, pw@k]
    constraints=np.r_[fh,-fh,fw,-fw,np.c_[g, np.zeros((nz,nz))],np.c_[gg,k]]
    limits=np.r_[1-s_lo,s_hi-1,1-t_lo,t_hi-1,h0,w0]
    b0=np.mean(c*w0)
    objective=np.r_[c@gg,c@k]/(nz*b0)
    # A feasible dual for the maximum projected loss certifies a lower bound on T.
    lp=linprog(-objective,A_ub=constraints,b_ub=limits,bounds=(0,None),method="highs")
    if not lp.success:
        raise ValueError(lp.message)
    dual=np.maximum(0,-lp.ineqlin.marginals)
    residual=np.maximum(0,objective-constraints.T@dual)
    # From the first pair of normalized channel constraints, sum x<=1-s_lo[0],
    # sum y<=1-t_lo[0] since the contribution of x to the latter is nonnegative.
    dual_upper=limits@dual+residual[:nz].max()*(1-s_lo[0])+residual[nz:].max()*(1-t_lo[0])
    lower_t=b0*(1-dual_upper)
    if lower_t>data["T"]+1e-8:
        raise ValueError("Time moment bound violated")
    return dict(probes=names,steady_error=steady_error,moment_error=moment_error,
                profile_error=profile_error,steady_ratios=sh.tolist(),moment_ratios=sw.tolist(),
                T_lower=lower_t,T_true=data["T"],norm_upper=prior["max_relaxed"],
                guaranteed_fraction=(lower_t-prior["max_relaxed"])/data["T"],
                observable_lower_fraction=max(0.,1-prior["max_relaxed"]/lower_t),
                true_fraction=data["true_V"]/data["T"])


def main():
    data=pulse_data(49,24,64,20261201,20.,0.)
    results=[]
    for names in (["405/45"],["405/45","405/0"],["405/45","365/0"],
                  ["405/45","405/0","365/0"],["matched","405/45"]):
        for steady,timing,shape in ((0,0,0),(.0002,.0002,0),(.001,.001,0),
                                  (.0002,.0002,.001)):
            results.append(readouts(data,names,steady,timing,shape))
    return dict(data=data,results=results)

if __name__=="__main__":
    result=main()
    (OUT/"pulse-bounds.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    for r in result["results"]:
        print(r["probes"],r["steady_error"],r["profile_error"],round(r["guaranteed_fraction"],6))
