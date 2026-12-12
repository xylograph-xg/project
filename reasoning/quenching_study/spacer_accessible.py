"""Check a nonquenchable emission fraction and independently fit the raw loss bounds."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

from .spacer_models import CURRENT, OUT, threshold


def observations(rows,mode):
    data=np.array([r["loss"] for r in rows])
    if mode=="point":
        return data,data
    return np.array([r[mode] for r in rows]).T


def fit_direct(rows,mode,kernel,free_fraction):
    lo,hi=observations(rows,mode)
    dist=np.array([r["L"] for r in rows])
    js=np.array([CURRENT.index(r["J"]) for r in rows])
    def predict(u):
        strength=u[js]
        distance=-u[3]*dist if kernel=="exp" else -4*np.log1p(u[3]*dist)
        return u[4]*expit(strength+distance)
    def constraints(u):
        pred=predict(u)
        return np.r_[pred-lo+u[-1],hi-pred+u[-1]]
    best=None
    for start in ((.68,.8),(.86,1.),(1.,.4)):
        f=start[0] if free_fraction else 1.
        opt=minimize(lambda u:u[-1],np.array([0.,.5,1.,start[1],f,.1]),method="SLSQP",
                     bounds=[(-12,15)]*3+[(0,30),(.01,1.) if free_fraction else (1.,1.),(0,.5)],
                     constraints=[dict(type="ineq",fun=constraints)],
                     options=dict(maxiter=300,ftol=2e-13))
        if opt.success and constraints(opt.x).min()>-1e-8 and (best is None or opt.fun<best.fun):
            best=opt
    if best is None:
        raise ValueError("No valid direct fit")
    return dict(extra=float(best.fun),b=float(best.x[3]),accessible_fraction=float(best.x[4]),
                amplitudes=np.exp(best.x[:3]).tolist(),pred=predict(best.x).tolist())


def reciprocal_range(rows,mode,extra):
    lows,highs=observations(rows,mode)
    if (lows<=extra).any():
        raise ValueError("Use a smaller bracket away from zero loss")
    low=(1/(highs+extra)).reshape(-1,3)
    high=(1/(lows-extra)).reshape(-1,3)
    # Given r, each depth must allow u_mid = r*u_low_current+(1-r)*u_high_current.
    # When the selected envelope includes overlapping currents this is an outer test.
    lo=max(0.,max((low[:,1]-high[:,2])/(high[:,0]-high[:,2])))
    hi=min(1.,min((high[:,1]-low[:,2])/(low[:,0]-low[:,2])))
    return float(lo),float(hi)


def main(out=OUT):
    rows=json.loads((out/"markers.json").read_bytes())
    archived=json.loads((out/"models.json").read_bytes())
    fits=[]
    for mode in ("point","center_interval","sd_outer"):
        for kernel in ("exp","plane"):
            for free in (False,True):
                r=fit_direct(rows,mode,kernel,free)
                if not free:
                    ref=next(v["extra_needed"] for v in archived if v["model"]==kernel
                             and v["errors"]==mode and len(v["depths"])==5)
                    np.testing.assert_allclose(r["extra"],ref,atol=2e-8)
                fits.append(dict(mode=mode,kernel=kernel,free=free,**r))
    invariants=[]
    for mode in ("point","center_interval","sd_outer"):
        def accepts(err):
            lo,hi=reciprocal_range(rows,mode,err)
            return lo<=hi
        eps=threshold(accepts,0,.005)
        invariants.append(dict(mode=mode,ranges=[reciprocal_range(rows[i:i+3],mode,0)
                          for i in range(0,len(rows),3)],extra=eps,
                          crossing=reciprocal_range(rows,mode,eps)))
    return dict(fits=fits,reciprocal_test=invariants)

if __name__=="__main__":
    result=main()
    print([(r["mode"],r["kernel"],r["free"],round(r["extra"],6),round(r["accessible_fraction"],4))
           for r in result["fits"]])
    print(result["reciprocal_test"])
