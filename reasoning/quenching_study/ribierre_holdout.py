"""External 5 to 8 nm holdout for the normalized IrG1 PL curves on fused silica."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.linalg import eigh_tridiagonal
from scipy.optimize import brentq, minimize_scalar

from .same_film import RUN


def modes(biot, number):
    # All positive roots satisfy u = j*pi+atan(Bi/u).
    j = np.arange(number)
    root = np.where(j==0, min(np.sqrt(biot),np.pi/2), j*np.pi+np.arctan(biot/np.maximum(1,j*np.pi)))
    for _ in range(12):
        correction = (root-j*np.pi-np.arctan(biot/root))/(1+biot/(root**2+biot**2))
        root -= correction
        if max(abs(correction)) < 2e-13:
            break
    if max(abs(root-j*np.pi-np.arctan(biot/root))) > 2e-11:
        raise ArithmeticError("Inaccurate Robin eigenvalues")
    weights = np.sinc(root/np.pi)**2 / (.5+.5*np.sinc(2*root/np.pi))
    return root,weights


def log_survival(t,L,D,S):
    if np.isinf(D):
        return -S*t/L
    if S==0:
        return np.zeros_like(t)
    # At all positive times in this experiment bound omitted heat by exp(-42).
    count = max(2,int(np.ceil(L*np.sqrt(42/(D*t.min()))/np.pi))+1)
    u,p = modes(S*L/D,count)
    rates = D*(u/L)**2
    return -rates[0]*t + np.log(np.exp(-t[:,None]*(rates-rates[0])) @ p)


def predicted(t,L,D,S,finite):
    sample = log_survival(t,L,D,S)
    return sample - log_survival(t,180.,D,S) if finite else sample


def metric(residual):
    return dict(rmse_log=np.sqrt(np.mean(residual**2)),max_abs_log=max(abs(residual)),
                mean_log=np.mean(residual))


def read(rows,L):
    return tuple(np.array([r[k] for r in rows if r["length_nm"]==L]) for k in ("time_us","log_g"))


def fit_external(rows,D,finite,shape_only):
    t,y = read(rows,5)
    th,yh = read(rows,8)
    def adjust(pred,obs):
        return pred - pred[0] + obs[0] if shape_only else pred
    def residual(S):
        pred = predicted(t,5,D,S,finite)
        return adjust(pred,y)-y
    fit = minimize_scalar(lambda s:np.mean(residual(np.exp(s))**2),
                          bounds=(np.log(.01),np.log(1000.)),method="bounded")
    S=np.exp(fit.x)
    dev = residual(S)
    val = adjust(predicted(th,8,D,S,finite),yh)-yh
    return dict(S=S,development=metric(dev),heldout=metric(val),holdout_prediction_minus_log_data=val.tolist())


def direct_check():
    # Mesh-centered finite volume with the Robin flux across a boundary half-cell.
    L,D,S=8.,35.,3.8
    n=320
    dx=L/n
    diagonal=np.full(n,2*D/dx**2)
    diagonal[[0,-1]] -= D/dx**2
    diagonal[0] += 1/(1/S+dx/(2*D))/dx
    lam,U=eigh_tridiagonal(diagonal,np.full(n-1,-D/dx**2))
    t=np.array([.1,.4,1.,2.8])
    f=(np.exp(-t[:,None]*lam) @ U.sum(axis=0)**2)/n
    diff=max(abs(np.log(f)-log_survival(t,L,D,S)))
    assert diff<2e-6
    return diff


def main():
    points=json.loads((RUN/"ribierre-points.json").read_bytes())
    rows=points["fig3_digitized"]["180"]
    # Fig.4 first filled square: R=1.83 nm, top ordinate in units of 1e-8 cm^2/s.
    published_D=300*(276-51)/(276-25)
    Ds=[20.,40.,published_D/2,published_D,2*published_D,np.inf]
    result=[]
    for finite in (False,True):
        for shape in (False,True):
            fits=[dict(D=None if np.isinf(D) else D,**fit_external(rows,D,finite,shape)) for D in Ds]
            result.append(dict(finite_reference=finite,anchored_at_first_bin=shape,candidates=fits))
    # Same measured traces plotted in Fig.2 without the exponential overlays.
    cols=np.array(points["fig2_ratio_columns"])
    cross=[]
    for i,L in enumerate((5,8)):
        t,y=read(rows,L)
        keep=(cols[:,0]>=t[0])&(cols[:,0]<=t[-1])
        cross.append(dict(length=L,**metric(cols[keep,i+1]-np.interp(cols[keep,0],t,y))))
    contrast=[]
    for thr,rr in points["fig3_digitized"].items():
        pairs=[]
        for L in (5,8):
            t,y=read(rr,L)
            sub=[]
            for keep in (t<=1.5,t>1.5,np.ones(len(t),bool)):
                slope,intercept=np.polyfit(t[keep],y[keep],1)
                sub.append(dict(S_apparent=-L*slope,intercept=intercept))
            pairs.append(dict(length=L,early_late_all=sub))
        contrast.append(dict(pixel_threshold=int(thr),fits=pairs))
    res=dict(published_TTA_D_approx=published_D,finite_volume_error=direct_check(),
             fits=result,fig2_cross_check=cross,digitization_sensitivity=contrast,
             notes="All scores in natural log g. Anchored holds the first heldout bin for amplitude, other bins test shape.")
    (RUN/"external-holdout.json").write_text(json.dumps(res,indent=2,allow_nan=False)+"\n")
    for case in result:
        print(case["finite_reference"],case["anchored_at_first_bin"],
              [(round(x["S"],3),round(x["development"]["rmse_log"],3),round(x["heldout"]["rmse_log"],3))
               for x in case["candidates"]])
    print(cross)

if __name__=="__main__":
    main()
