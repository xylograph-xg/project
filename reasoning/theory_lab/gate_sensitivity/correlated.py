"""Certified shared-offset lower bound and a constructive finite-gap upper bound.

The common-offset square is covered by boxes. Each covered cell is certified
by the outer ratio intervals, never by a sampling estimate of the maximum.
"""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json

import numpy as np
from scipy.optimize import brentq

from theory_lab.gate_sensitivity.sensitivity import HERE, TIMES, SIGNS, certificate, cross, extract, finite_witness, ratio_box, read_matrix



def model_cross(gap):
    a, b, c = np.diff(TIMES)*.0005*gap
    return np.sinh(a+b)*np.sinh(b+c)/(np.sinh(a)*np.sinh(c))


def witness(box):
    if box is None or certificate(box)[0]:
        return None
    lo, hi = box
    for sign in [1,-1]:
        r = np.where(SIGNS == sign, hi, lo)
        if np.all(sign*np.diff(r)>0) and cross(r)>6:
            gap = brentq(lambda g:model_cross(g)-cross(r), 1e-7, 1000.)
            z = np.expm1(-gap*.001*(TIMES-TIMES[0]))
            z /= z[-1]
            design = np.stack([np.ones(4), z, -r*z],axis=1)
            a,b,d = np.linalg.lstsq(design,r,rcond=None)[0]
            if d > -1 and max(abs((a+b*z)/(1+d*z)-r)) < 1e-9:
                return dict(gap_per_us=gap, coefficients=[a,b,d], ratios=r.tolist())
    return finite_witness(box)


def common_box(y, e, scale, share, center, radius):
    shift = (scale*share*e*center)[:,None]
    return ratio_box(y+shift, scale*e*(1-share+share*radius))


def upper_witness(y,e,s,f):
    for c in itertools.product([-1.,0.,1.], repeat=2):
        box = common_box(y,e,s,f,np.array(c),0.)
        candidate = witness(box)
        if candidate:
            return dict(common_unit=c, **candidate)
    return None


def prove(y,e,s,f,limit=250000):
    cells = [(np.zeros(2), 1.)]
    count = 0
    while cells and count < limit:
        c,rad = cells.pop()
        count += 1
        if certificate(common_box(y,e,s,f,c,rad))[0]:
            continue
        if rad < 2**-30:
            return False, count
        half = .5*rad
        for point in itertools.product([-half,half],repeat=2):
            cells.append((c+point,half))
    return not cells, count


def main():
    fields,t,m,_,_ = read_matrix()
    y,e,*_ = extract(fields,t,m,2,"original")
    rows = []
    for f in [0.,.25,.5,.75,.9,1.]:
        lo,hi = 0.,1.
        while upper_witness(y,e,hi,f) is None and hi<64:
            lo,hi = hi,hi*2
        found = upper_witness(y,e,hi,f)
        if not found:
            lower = 32.
            proved, cells = prove(y,e,lower,f)
            assert proved
            rows.append(dict(share=f,lower=lower,upper=None,cells=cells))
            continue
        for _ in range(25):
            mid = (lo+hi)/2
            if upper_witness(y,e,mid,f):
                hi = mid
            else:
                lo = mid
        upper = hi + .0001
        for slack in [.0002,.0005,.001,.005,.01,.05,.1,.5,1.]:
            lower = lo-slack
            ok,cells = prove(y,e,lower,f)
            if ok:
                break
        assert ok
        rows.append(dict(share=f,lower=lower,upper=upper,cells=cells,witness=upper_witness(y,e,upper,f)))
    (HERE/"correlated.json").write_text(json.dumps(rows,indent=2,allow_nan=False)+"\n")

if __name__ == "__main__":
    main()
