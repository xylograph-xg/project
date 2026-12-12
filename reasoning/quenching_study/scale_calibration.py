"""The common thickness-scale gauge and the size of its optical breaking."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import brentq, minimize_scalar

from .same_film import RUN
from .thickness_field import Response,direct_loss
from .thickness_optics import LENGTHS,RUN as INPUT
from .thickness_pair import loss as uniform


def best_at_scale(lengths,y):
    model=Response(lengths)
    def fit(D):
        a,h=model.coefficients(D)
        def implied(e):
            return (max(0.,max(a/(y+e)-h)),min(a/(y-e)-h))
        def gap(e):
            lower,upper=implied(e)
            return lower-upper
        if gap(0.)<=0:return 0.,np.mean(implied(0.))
        high=min(y)*.999
        if gap(high)>0:return 1.,1.
        e=brentq(gap,0.,high,xtol=2e-15)
        return e,np.mean(implied(e))
    ds=np.geomspace(.5,1e5,251)
    vals=np.array([fit(D)[0] for D in ds])
    candidates=[(vals[0],ds[0]),(fit(np.inf)[0],np.inf)]
    for i in np.flatnonzero((vals[1:-1]<vals[:-2])&(vals[1:-1]<=vals[2:]))+1:
        opt=minimize_scalar(lambda D:fit(D)[0],bounds=ds[[i-1,i+1]],method='bounded',
                            options={'xatol':4e-13})
        candidates.append((opt.fun,opt.x))
    e,D=min(candidates)
    actual_e,v=fit(D)
    predicted=np.array([direct_loss(L,D,1/v) for L in lengths])
    np.testing.assert_allclose(max(abs(predicted-y)),e,atol=3e-10,rtol=0)
    return dict(D=D,S=1/v,epsilon=e,BVP=predicted.tolist())


def sensitivity(mult):
    ls=np.array(LENGTHS)
    def y(v):
        D,S=np.exp(v[:2])
        lengths=ls*np.exp(v[2]) if mult else ls+v[2]
        return Response(lengths).loss(D,1/S)
    p=np.array([np.log(20.),np.log(5.),0.])
    delta=1e-5
    J=np.array([(y(p+n*delta)-y(p-n*delta))/(2*delta) for n in np.eye(3)]).T
    sv=np.linalg.svd(J,compute_uv=False)
    return dict(J=J.tolist(),singular_values=sv.tolist(),condition=sv[0]/sv[-1])


def main():
    ls=np.array(LENGTHS)
    y=np.array(json.loads((INPUT/'profiles.json').read_bytes())['loss'])
    rows=[]
    for mode,values in [('relative',(-.02,-.01,.01,.02)),('additive_nm',(-.1,-.05,.05,.1))]:
        for val in values:
            actual=ls*(1+val) if mode=='relative' else ls+val
            row=dict(mode=mode,shift=val,**best_at_scale(actual,y))
            if mode=='relative':
                d0=np.array([uniform(L,20.,1.,5.) for L in ls])
                scaled=np.array([uniform(L,20*(1+val)**2,1.,5*(1+val)) for L in actual])
                row['uniform_max_abs_difference']=max(abs(scaled-d0))
                assert row['uniform_max_abs_difference']<1e-13
            rows.append(row)
    (RUN/'scale-calibration.json').write_text(json.dumps(dict(rows=rows,local={
          'logD_logS_logThicknessScale':sensitivity(True),'logD_logS_additive_nm':sensitivity(False)}),
          indent=2,allow_nan=False)+'\n')
    print([(x['mode'],x['shift'],x['D'],x['epsilon']) for x in rows])

if __name__=='__main__':
    main()
