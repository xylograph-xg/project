"""Predict a second excitation from the entire first-color thickness series before exposing it."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

from .lateral_sheet import solve_1d,solve_3d
from .pulse_ratio import PAIR
from .same_film import DETECT,Film,RUN,field,intensity
from .same_film_lateral import atomic_json
from .sheet_thickness import BOX,GROUPS,RATIOS,digest,inputs


def ratio_limits(L,pieces):
    if not pieces:return None
    def convert(v):return np.inf if v==1 else 20*v/(1-v)
    def objective(point):
        length,u=point
        a,_,_=Film(length,PAIR,128).coefficients(convert(u))
        return a[1]/a[0]
    values=[]
    for lo,hi in pieces:
        bounds=[(L-.1,L+.1),(lo/(20+lo),1 if hi is None else hi/(20+hi))]
        for s in (-1,1):
            initial=[(x,y) for x in np.linspace(*bounds[0],3) for y in np.linspace(*bounds[1],7)]
            best=min(initial,key=lambda p:s*objective(p))
            opt=minimize(lambda p:s*objective(p),best,bounds=bounds,method='L-BFGS-B',
                         options={'ftol':1e-15,'gtol':1e-10})
            values.extend((objective(best),s*opt.fun))
    return min(values),max(values)


def predict(dev,held):
    raw=dev['development']+[held['heldout']]
    rows=[]
    for fit in held['results']:
        kind,R=fit['kind'],fit['R']
        forecasts=[]
        for l,res in zip((5,10,15),raw):
            ry=ratio_limits(l,fit['D_final'])
            if ry is None:forecasts.append(None);continue
            y=res['mean' if kind=='mean' else 'mean_potential']
            forecasts.append([ry[0]*(y-.001)-.001,ry[1]*(y+.001)+.001])
        rows.append(dict(kind=kind,R=R,primary_D=fit['D_final'],conservative_secondary=forecasts))
    return rows


def one(L,holes,nx,nz,seed):
    box,q=inputs(L,nx,nz,holes,seed)
    dz=10/nz;z=(np.arange(len(q))+.5)*dz
    g=np.array([intensity(field(L,ch),z) for ch in PAIR])
    c=intensity(field(L,DETECT),z)
    k=np.ones(len(z))
    h0=solve_1d(k,c,dz)
    h,res=solve_3d(q+1.,c,dz,box/nx,20.,0.)
    mean=solve_1d(1+q.mean(axis=(1,2)),c,dz)
    ds=g@(h0-h.mean(axis=(1,2)))/(g@h0)
    homogeneous=g@(h0-mean)/(g@h0)
    return dict(seed=seed,loss=ds.tolist(),mean_potential=homogeneous.tolist(),residual=res)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--holes',required=True,type=int,choices=tuple(GROUPS))
    parser.add_argument('--fine',action='store_true')
    args=parser.parse_args()
    holes=args.holes
    coarse,fine,n=GROUPS[holes]
    nx,nz=(fine,96) if args.fine else (coarse,48)
    if args.fine:n=8
    tag=f'{holes}-{nx}-{nz}'
    prediction_path=BOX/f'color-prediction-{tag}.json'
    input_hash=''.join(digest(BOX/f'{stem}-{tag}.json') for stem in ('predict','score'))
    if not prediction_path.exists():
        budget=predict(*[json.loads((BOX/f'{stem}-{tag}.json').read_bytes()) for stem in ('predict','score')])
        atomic_json(prediction_path,dict(primary_hashes=input_hash,predictions=budget))
    pred=json.loads(prediction_path.read_bytes())
    if pred['primary_hashes']!=input_hash:raise ValueError("First-color inputs changed")
    token=hashlib.sha256((digest(prediction_path)+digest(Path(__file__))+digest(RUN/'sheet-color-protocol.md')).encode()).hexdigest()
    path=BOX/f'color-evidence-{tag}.json'
    data=json.loads(path.read_bytes()) if path.exists() else dict(signature=token,rows={})
    if data['signature']!=token:raise ValueError("Second-color input conflict")
    for L in (5,10,15):
        rows=data['rows'].setdefault(str(L),[])
        actual=BOX/f'{"held" if L==15 else "train"}-{tag}.json'
        primary=json.loads(actual.read_bytes())['films'][str(L)]
        for i in range(len(rows),n):
            record=one(L,holes,nx,nz,primary[i]['seed'])
            if abs(record['loss'][0]-primary[i]['d'])>1e-12:raise ArithmeticError("Different primary")
            rows.append(record);atomic_json(path,data)
    print(tag,[(L,np.mean([r['loss'] for r in data['rows'][str(L)]],axis=0)) for L in (5,10,15)])

if __name__=='__main__':
    main()
