"""Paired residual replay with exact time lags within each of two gate pairs."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np

from theory_lab.gate_sensitivity.correlated import model_cross
from theory_lab.gate_sensitivity.sensitivity import HERE, TIMES, cross, extract, read_matrix
from scipy.optimize import brentq



def values(signal, residual, scale):
    a,b = signal
    assert (b[:,None]+scale*residual[1]).min()>0
    v = (a[:,None]+scale*residual[0])/(b[:,None]+scale*residual[1])
    return [v[0,:-100,None], v[1,100:,None], v[2,None,:-200], v[3,None,200:]]


def possible(left, right):
    # A cell in the common scalar amplitude maps to four fractional-linear
    # intervals. Enclose all points in the Cartesian box to certify exclusion.
    l = [np.minimum(x,y) for x,y in zip(left,right)]
    h = [np.maximum(x,y) for x,y in zip(left,right)]
    constant = np.maximum(np.maximum(l[0],l[1]),np.maximum(l[2],l[3])) <= np.minimum(np.minimum(h[0],h[1]),np.minimum(h[2],h[3]))
    if constant.any():
        return True
    for lower,upper in [(l,h), ([-x for x in h],[-x for x in l])]:
        ordered = True  # necessary pairwise order conditions
        for i in range(3):
            for j in range(i+1,4):
                ordered = ordered & (lower[i] <= upper[j])
        a,b,c,d = upper[0],lower[1],upper[2],lower[3]
        margin = (c-a)*(d-b)-6*(b-a)*(d-c)
        if np.any(ordered & ((b<=a)|(d<=c)|(margin>=0))):
            return True
    return False


def point(signal,residual,s):
    answers=[]
    for polarity in [1,-1]:
        v = values(signal,residual,polarity*s)
        a,b,c,d = v
        monotone = ((a<b)&(b<c)&(c<d)) | ((a>b)&(b>c)&(c>d))
        with np.errstate(divide="ignore",invalid="ignore"):
            cr=(c-a)*(d-b)/((b-a)*(d-c))
        cr=np.where(monotone,cr,-np.inf)
        if monotone.any():
            i,j=np.unravel_index(cr.argmax(),cr.shape)
            answers.append((float(cr[i,j]),polarity,[int(i),int(j)],[float(k) for k in [a[i,0],b[i,0],c[0,j],d[0,j]]]))
    return max(answers,default=(0,0,None,None))


def profile(signal,noise,first):
    lo,hi=0.,.25
    while point(signal,noise,hi)[0] <= 6:
        lo,hi = hi,hi+.05
        if hi >= 6:
            raise ArithmeticError("no crossing in search domain")
    for _ in range(28):
        mid=(lo+hi)/2
        if point(signal,noise,mid)[0]>6:
            hi=mid
        else:
            lo=mid
    low,high=lo-.00001,hi+.00001
    cells=[(0,low)]
    count=0
    while cells:
        a,b=cells.pop()
        count+=1
        if any(possible(values(signal,noise,sign*a),values(signal,noise,sign*b)) for sign in [1,-1]):
            if b-a <= 1e-10 or count >= 100000:
                raise ArithmeticError("earlier feasible or unresolved at subdivision limit")
            mid=(a+b)/2
            cells.extend([(a,mid),(mid,b)])
    cap,sign,(i,j),r = point(signal,noise,high)
    gap=brentq(lambda g:model_cross(g)-cap,1e-7,500.)
    z=np.expm1(-gap*.001*(TIMES-TIMES[0]))
    z/=z[-1]
    design=np.stack([np.ones(4),z,-np.array(r)*z],axis=1)
    aa,bb,dd=np.linalg.lstsq(design,r,rcond=None)[0]
    assert dd>-1 and np.max(abs((aa+bb*z)/(1+dd*z)-r))<1e-9
    return dict(starts=2*(noise.shape[1]-100)*(noise.shape[1]-200), at_unit=point(signal,noise,1.),
                bracket=[low,high], certified_cells=count,
                witness=dict(polarity=sign, starts_ns=[first+i,first+i+100,first+j,first+j+200],
                             cross=cap, gap_per_us=gap, ratios=r, coefficients=[aa,bb,dd]))


def main():
    f,t,m,*_=read_matrix()
    y,_,_,_,means,_=extract(f,t,m,2,"original")
    results={}
    for a,b in [(-500,-80),(-540,0)]:
        noise=means[:,np.arange(a,b-79)-t[0]]
        results[str((a,b))]=profile(y,noise,a)
    (HERE/"replay.json").write_text(json.dumps(results,indent=2,allow_nan=False)+"\n")

if __name__=="__main__":
    main()
