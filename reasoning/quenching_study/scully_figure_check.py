"""Compare the published model line with Eq. (3), then stress the clear glass markers."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from PIL import Image
from scipy.optimize import brentq,minimize_scalar

from .same_film import RUN
from .scully_holdout import Series


def main():
    records=json.loads((RUN/'scully-points.json').read_bytes())
    p=records['points']
    mask=np.asarray(Image.open(RUN/'scully-fig1.png'))>128
    pairs=[]
    # Use only columns clear of marker/error bars and the legend. Two separate
    # short runs are the printed glass and quenched prediction lines.
    for x in range(1030,1489):
        if any(abs(x-r['x'])<24 for r in p):continue
        ys=np.flatnonzero(mask[50:485,x])+50
        blocks=np.split(ys,np.where(np.diff(ys)>1)[0]+1)
        lines=[c.mean() for c in blocks if 2<=len(c)<=10]
        if len(lines)!=2:continue
        pairs.append([(x-911.5)/39.075,(488.5-lines[0])/85.4,(488.5-lines[1])/85.4])
    t,glass,quench=np.array(pairs).T
    m=glass@t/(t@t)
    def score(ell):
        residual=quench-m*(t-ell*np.tanh(t/ell))
        return np.sqrt(np.mean(residual**2))
    est=minimize_scalar(score,bounds=(2,12),method='bounded')
    # The line diagnoses axis calibration, never augments the experimental sample.
    tests=[]
    kept=[r for r in p if r['use'] and r['substrate']=='glass']
    for omitted in [None]+[r['id'] for r in kept]:
        sub=[r for r in kept if r['id']!=omitted]
        for xwidth in (0.,.55,1.):
            model=Series(sub,'optical',xwidth)
            def gap(rel):
                lo,hi=model.reference_range(rel,.1)
                return lo-hi
            er=brentq(gap,0.,.8) if gap(0)>0 else 0.
            tests.append(dict(omitted=omitted,thickness_halfwidth=xwidth,minimum_relative=er))
    out=dict(model_curve_only=dict(columns=len(t),range_nm=[min(t),max(t)],glass_slope=m,
             apparent_ell=est.x,printed_ell=6.,rms_at_6=score(6),rms_best=est.fun),
             glass_leave_one_out=tests)
    (RUN/'scully-figure-check.json').write_text(json.dumps(out,indent=2)+'\n')
    print(out['model_curve_only'],min(r['minimum_relative'] for r in tests if r['thickness_halfwidth']==.55))

if __name__=='__main__':
    main()
