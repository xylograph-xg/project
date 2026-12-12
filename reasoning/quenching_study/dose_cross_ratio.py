"""Four dose states on one film, with independent bounded read and dose errors."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json

import numpy as np
from scipy.linalg import solve_banded
from scipy.optimize import brentq

from .same_film import DETECT, REFERENCE, RUN, field, intensity
from .sheet_inverse import Curve, ROOT

DOSE = np.array([0., .5, 1., 2.])


def cross(v):
    a, b, c, d = v
    return (a-c)*(b-d)/((a-d)*(b-c))


def first_overlap_centred(v, target, widths):
    """Extreme cross ratios lie at corners while adjacent boxes are disjoint."""
    signs = np.array(list(itertools.product((-1., 1.), repeat=4)))
    def gap(e):
        lo, hi = np.quantile([cross(v + e*s*widths) for s in signs], [0., 1.])
        return max(lo-target, target-hi)
    if gap(0.) <= 1.e-13:
        return 0.
    hi = min(abs(np.diff(v))/(widths[:-1]+widths[1:]))*.999
    return brentq(gap, 0., hi, xtol=1.e-14)


def summary(signal):
    observed = cross(signal)
    return dict(intensity=signal.tolist(), ratio=observed, relative_shift=observed/cross(DOSE)-1,
                intensity_halfwidth=first_overlap_centred(signal,cross(DOSE),np.ones(4)),
                dose_halfwidth=first_overlap_centred(DOSE,observed,np.ones(4)))


def depth_response(n, uniform=False):
    dz=10/n
    z=(np.arange(n)+.5)*dz
    g=intensity(field(10,REFERENCE),z)
    c=intensity(field(10,DETECT),z)
    q=3*np.exp(-z/1.7)
    if uniform:
        q=np.ones(n); g=np.ones(n); c=np.ones(n)
    t=20/dz**2
    band=np.zeros((3,n))
    band[0,1:]=-t; band[2,:-1]=-t
    y=[]
    for dose in DOSE:
        band[1]=1+2*t+dose*q
        band[1,[0,-1]]-=t
        y.append(c@solve_banded((1,1),band,g))
    return np.array(y)/y[0]


def main():
    rows={'point':summary(1-.51*DOSE/(1+.8*DOSE)),
          'uniform_bulk':summary(depth_response(128,True)),
          'variable_bulk':summary(depth_response(256)),
          'variable_bulk_fine':summary(depth_response(512))}
    for holes in (256,1024):
        cell=json.loads((ROOT/f'sheet-{holes}-10-0-0.json').read_bytes())
        curve=Curve(cell,20)
        for color in (0,1):
            y=np.array([1-curve.flux(a)[0][color] for a in DOSE])
            rows[f'sheet_{holes}_pump_{color}']=summary(y)
    result=dict(doses=DOSE.tolist(),dose_ratio=cross(DOSE),cases=rows,
                units='Absolute halfwidth per independently uncertain state. Other error source zero. Target = centre values.')
    (RUN/'dose-cross-ratio.json').write_text(json.dumps(result,indent=2)+'\n')
    for key,row in rows.items():
        print(key,row['relative_shift'],row['intensity_halfwidth'],row['dose_halfwidth'])


if __name__=='__main__':
    main()
