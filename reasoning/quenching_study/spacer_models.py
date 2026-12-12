"""Compare shared, exponential and plane-Förster loss odds on the same raw PL intervals."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import linprog
from scipy.special import logit

from . import RUN

OUT = RUN.parent / "quench-spacer"
TRAIN = (0,1,3)
TEST = (2,4)
CURRENT = (.1,1,10)


def intervals(data, layer_ids, mode, extra):
    bands=[]
    for row in data:
        if row["L"] not in layer_ids:
            continue
        bounds = [row['loss']]*2 if mode=='point' else row[mode]
        low,high=np.clip([bounds[0]-extra,bounds[1]+extra],0,1)
        bands.append((row['L'],row['J'],logit(low),logit(high)))
    return bands


def parameter_bounds(model,bands):
    # d/(1-d) = a_j exp(-bL) or a_j/(1+bL)^4. Eliminate each intercept at fixed b.
    low,high=0.,np.inf
    for L,J,left,_ in bands:
        if np.isneginf(left):
            continue
        for other,K,_,right in bands:
            if J!=K or np.isposinf(right):
                continue
            if model=='exp':
                coeff,limit=L-other,right-left
            elif model=='plane':
                ratio=np.exp((right-left)/4)
                coeff,limit=L-ratio*other,ratio-1
            else:
                raise ValueError(model)
            if coeff>1e-14:
                high=min(high,limit/coeff)
            elif coeff< -1e-14:
                low=max(low,limit/coeff)
            elif limit< -1e-12:
                return None
    return None if high<low-1e-12 else (low,high)


def arbitrary_kernel(bands):
    # One independent log-odds intercept per current and a positive kernel shared across currents.
    depths=sorted({r[0] for r in bands})
    n=len(CURRENT)+len(depths)
    a,rhs=[],[]
    for L,J,lo,hi in bands:
        row=np.zeros(n)
        row[CURRENT.index(J)]=row[len(CURRENT)+depths.index(L)]=1
        if np.isfinite(hi):
            a.append(row)
            rhs.append(hi)
        if np.isfinite(lo):
            a.append(-row)
            rhs.append(-lo)
    bounds=[(None,None)]*n
    bounds[len(CURRENT)]=(0.,0.)
    opt=linprog(np.zeros(n),A_ub=a,b_ub=rhs,bounds=bounds,method='highs')
    return opt.success


def feasible(model,bands):
    if model=='shared':
        return arbitrary_kernel(bands)
    return parameter_bounds(model,bands) is not None


def threshold(predicate,low,high):
    if predicate(low):
        return low
    if not predicate(high):
        raise ValueError("unbracketed feasibility transition")
    for _ in range(35):
        mid=(low+high)/2
        if predicate(mid):
            high=mid
        else:
            low=mid
    return high


def predictions(model,bands):
    result={}
    for L in TEST:
        for J in CURRENT:
            def accepts_above(l):
                return feasible(model,bands+[(L,J,logit(l),np.inf)])
            def accepts_below(h):
                return feasible(model,bands+[(L,J,-np.inf,logit(h))])
            lo=threshold(accepts_below,0.,1.)
            hi=1-threshold(lambda complement:accepts_above(1-complement),0.,1.)
            result[f'{L}/{J}']=[lo,hi]
    return result


def main(out=OUT):
    data=json.loads((out/'markers.json').read_text())
    out=[]
    for mode in ('point','center_interval','sd_outer'):
        for depths in [TRAIN,range(5)]:
            for model in ('shared','exp','plane'):
                eps=threshold(lambda e:feasible(model,intervals(data,depths,mode,e)),0.,.15)
                row=dict(model=model,errors=mode,depths=list(depths),extra_needed=eps)
                if depths==TRAIN and model!='shared':
                    for extra in (0.,.01):
                        bands=intervals(data,depths,mode,extra)
                        br=parameter_bounds(model,bands)
                        if br is not None:
                            row[str(extra)]=dict(parameter=br,pred=predictions(model,bands))
                out.append(row)
    return out
if __name__=='__main__':
    result=main()
    for r in result:print(r['errors'],len(r['depths']),r['model'],round(r['extra_needed'],6))
