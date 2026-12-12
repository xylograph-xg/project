"""Transmission between four ordered, optically localized depth windows on one film."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
from scipy.linalg import solve_banded

from .lateral_sheet import depth_inputs, point_sheet, solve_3d
from .same_film import RUN

OUT = RUN / "disjoint"
SHIFTS = (0., .5, 2.)


def window(nz, start, width):
    edges = np.linspace(0., 10., nz+1)
    weights = np.maximum(0., np.minimum(edges[1:],start+width)-np.maximum(edges[:-1],start))
    return weights/weights.sum()


def signals(rate, box, detectors, pumps, shift):
    nz, nx, _ = rate.shape
    dz = 10/nz
    columns = []
    residuals = []
    for detector in detectors:
        h, residual = solve_3d(rate,detector/dz,dz,box/nx,20.,shift)
        columns.append(np.array(pumps)@h.mean(axis=(1,2)))
        residuals.append(residual)
    return np.array(columns).T,max(residuals)


def log_cross(t):
    return np.log(t[0,0]*t[1,1]/(t[1,0]*t[0,1]))


def geometry(nx,nz,holes,seed):
    box,q = point_sheet(nx,nz,holes,seed)
    z,k,_,_=depth_inputs(nz)
    return box,q,z,k[:,None,None]


def choose():
    nx,nz,holes,seed = 49,48,64,20261201
    box,q,_,k = geometry(nx,nz,holes,seed)
    best=None
    for width in (.5,1.):
        starts=np.arange(0.,10.-width+.01,.5)
        ws=[window(nz,x,width) for x in starts]
        for s in SHIFTS:
            block,tol=signals(q+k,box,ws,ws,s)
            for sel in itertools.combinations(range(len(ws)),4):
                a,b,c,d = sel
                if min(np.diff(starts[list(sel)])) < width or starts[c]-starts[b] < width+10/nz:
                    continue
                table = block[np.ix_([a,b],[c,d])]
                effect = abs(log_cross(table))
                if best is None or effect>best['effect']:
                    best=dict(width=width,starts=starts[list(sel)].tolist(),shift=s,effect=effect,
                              signals=table.tolist(),solver_residual=tol)
    (OUT/'development.json').write_text(json.dumps(best,indent=2)+'\n')
    return best


def test_1d(nz,ws,s):
    rng=np.random.default_rng(6049)
    worst=0.
    for _ in range(24):
        face=np.exp(rng.uniform(np.log(.7),np.log(190),size=nz-1))/(10/nz)**2
        b=np.zeros((3,nz))
        b[0,1:]=b[2,:-1]=-face
        b[1]=rng.uniform(.7,20,size=nz)+s
        b[1,1:]+=face
        b[1,:-1]+=face
        h=solve_banded((1,1),b,np.array(ws[2:]).T/(10/nz))
        worst=max(worst,abs(log_cross(np.array(ws[:2])@h)))
    assert worst<1e-11
    return worst


def validate(nx,nz,holes,seed,controls=False):
    best=json.loads((OUT/'development.json').read_text())
    a,b,c,d=best['starts']
    width,s=best['width'],best['shift']
    ws=[window(nz,x,width) for x in (a,b,c,d)]
    box,q,z,k=geometry(nx,nz,holes,seed)
    table,tol=signals(q+k,box,ws[2:],ws[:2],s)
    row=dict(seed=seed,holes=holes,nx=nx,nz=nz,signals=table.tolist(),log_cross=log_cross(table),residual=tol)
    if controls:
        row['scalar_variable_D_and_k_max_log_cross']=test_1d(nz,ws,s)
        cut=(b+width+c)/2
        one=[]
        for loc in (z<cut,z>=cut):
            rate=np.where(loc[:,None,None],q,q.mean(axis=(1,2),keepdims=True))+k
            t,_=signals(rate,box,ws[2:],ws[:2],s)
            one.append(log_cross(t))
        row['lateral_only_on_one_side']=one
        # Known mislocalization example on a scalar absorbing film, replacing
        # a fraction of pump 1 by detector 2. Bound applies only to this leakage.
        rate=(q.mean(axis=(1,2))+k[:,0,0])[:,None,None]
        t,_=signals(rate,box,ws[2:],ws[:2]+[ws[-1]],s)
        polluted=[]
        for f in (.0001,.001,.01):
            u=t[:2].copy()
            u[0]=(1-f)*u[0]+f*t[2]
            polluted.append([f,log_cross(u)])
        row['leakage_examples']=polluted
    return row


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['develop','validate'])
    parser.add_argument('--holes',type=int,default=64)
    parser.add_argument('--nx',type=int,default=49)
    parser.add_argument('--nz',type=int,default=48)
    parser.add_argument('--start',type=int,default=83601)
    parser.add_argument('--count',type=int,default=1)
    args=parser.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.stage=='develop':
        print(choose())
        return
    rows=[]
    for seed in range(args.start,args.start+args.count):
        row=validate(args.nx,args.nz,args.holes,seed,controls=seed==args.start)
        rows.append(row)
        path=OUT/f"validation-{args.holes}-{args.nx}-{args.nz}-{args.start}.json"
        tmp=path.with_suffix('.tmp')
        tmp.write_text(json.dumps(rows,indent=2,allow_nan=False)+'\n')
        tmp.replace(path)
    print(args.holes,args.nx,args.nz,len(rows),log_cross(np.mean([r['signals'] for r in rows],axis=0)))

if __name__=='__main__':
    main()
