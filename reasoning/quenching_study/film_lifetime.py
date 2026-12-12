"""Independent per-film intrinsic decay intervals and the corresponding interface tolerance."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from functools import lru_cache

import numpy as np
from scipy.optimize import brentq, least_squares

from .paired_thickness import Profile
from .same_film import RUN
from .thickness_field import Response
from .thickness_optics import LENGTHS,RUN as INPUT,diffusivity


class RateBox:
    def __init__(self,L,width,n=7):
        self.L=L
        self.lengths=np.linspace(L-.1,L+.1,n)
        self.model=Response(self.lengths,384)
        self.k=np.unique(np.linspace(1-width,1+width,n))
    @lru_cache(maxsize=3500)
    def coeff(self,D):
        # v=1/S=(a(D/k)/y-h(D/k))/k, holding each film's D fixed.
        a,h=zip(*(self.model.coefficients(D/k) for k in self.k))
        return np.array(a)/self.k[:,None],np.array(h)/self.k[:,None]
    def inverse(self,D,y,e):
        a,h=self.coeff(D)
        return [np.min(a/(y+e)-h),np.max(a/(y-e)-h)]
    def forecast(self,D,lo,hi):
        a,h=self.coeff(D)
        return [np.min(a/(hi+h)),np.max(a/(lo+h))]
    def realize(self,D,S,y,e):
        a,h=self.coeff(D)
        ds=a/(1/S+h)
        mi=np.unravel_index(ds.argmin(),ds.shape);ma=np.unravel_index(ds.argmax(),ds.shape)
        ends=[np.array([self.k[i],self.lengths[j]]) for i,j in (mi,ma)]
        target=np.clip(y,ds[mi],ds[ma])
        def along(t):
            k,L=(1-t)*ends[0]+t*ends[1]
            return k,L,Response([L]).loss(D/k,k/S)[0]
        if abs(ds[mi]-target)<1e-9:p=along(0.)
        elif abs(ds[ma]-target)<1e-9:p=along(1.)
        else:p=along(brentq(lambda t:along(t)[2]-target,0.,1.))
        from .thickness_field import direct_loss
        calc=direct_loss(p[1],D/p[0],S/p[0])
        assert abs(calc-y)<=e+1e-8
        return dict(k=p[0],L=p[1],S=S,d=calc)


def main():
    original=json.loads((INPUT/'profiles.json').read_bytes())
    y=original['loss']
    rows=[]
    def boxes(w,n=7):return [RateBox(L,w,n) for L in LENGTHS]
    for b in (0.,.01,.02,.05,.1):
        pairs=boxes(b)
        for e in (0.,.001):
            dev=Profile(pairs,y[:2],e)
            out=[]
            for R in (1.,1.05,1.1):
                pieces=dev.ranges(R)
                out.append(dict(R=R,heldout=dev.predict_all(pieces,R),D40_dev=dev.predict(2/3,R)))
            full=Profile(pairs,y,e)
            for row in out:
                row['D']=[[diffusivity(a),None if b==1 else diffusivity(b)] for a,b in full.ranges(row['R'])]
            rows.append(dict(kw=b,e=e,R40=full.ratio(40.),cases=out))
    critical=[]
    for e in (0.,.001):
        def margin(b):return Profile(boxes(b),y,e).margin(2/3,1.)
        b=brentq(margin,0.,.25)
        ps=boxes(b,19)
        fit=Profile(ps,y,e)
        low,high=fit.intervals(2/3).T
        S=2/(max(low)+min(high))
        critical.append(dict(e=e,kw=b,shared_S=S,refined_margin=fit.margin(2/3,1.),
                             films=[p.realize(40.,S,v,e) for p,v in zip(ps,y)]))
    (RUN/'film-lifetime.json').write_text(json.dumps(dict(cases=rows,critical=critical),indent=2)+'\n')
    print([(v['kw'],v['R40']) for v in rows if v['e']==.001],critical)

if __name__=='__main__':
    main()
