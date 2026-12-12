"""Apply two-color/dual-detector observables to independent archived 3-D sheet geometries."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np

from .lateral_sheet import depth_inputs,point_sheet,solve_1d,solve_3d
from .pulse_ratio import HOLD,PAIR,TRAIN,interval,shape_ratio
from .same_film import RUN,field,intensity

READOUT=(0.,2.,.5)
DETECTIONS=((520,0),(560,60))
FIRST_SEED=83601


def summary(delta,e=.0025):
    ratio=delta[:,1,:]/delta[:,0,:]
    q=ratio[:,0]
    bins=[interval(10.,x,e) for x in q]
    log_cross=np.log(ratio[:,1]/ratio[:,0])
    result=dict(ratio=q.tolist(),log_cross=log_cross.tolist(),common_D20=False,
                held_compatible=False,development=False,apparent_D=None,apparent_k=None)
    if any(b is None for b in bins[:2]):
        return result
    (lo,hi),(lo2,hi2)=bins[:2]
    result["common_D20"]=bool(min(hi,hi2-2/20)>=max(lo,lo2-2/20,0))
    if hi2<=lo:
        return result
    result["development"]=True
    # Third s is an interpolation of b values; account for positive inverse diffusion.
    points=[(b,w) for b in (lo,hi) for w in (lo2,hi2) if w>=b]
    for z in (max(lo,lo2),min(hi,hi2)):
        if lo<=z<=hi and lo2<=z<=hi2:
            points.append((z,z))
    forecasts=[shape_ratio(10.,b+(w-b)*.25) for b,w in points if np.isfinite(b+w)]
    if forecasts:
        bounds=[min(forecasts),max(forecasts)]
        result["forecast"]=bounds
        result["held_compatible"]=bool(bounds[0]<=q[2]/(1-e) and bounds[1]>=q[2]/(1+e))
    exact=[interval(10.,x,0.) for x in q[:2]]
    if None not in exact:
        b,w=[j[0] for j in exact]
        if w>b and np.isfinite(w):
            result.update(apparent_D=2/(w-b),apparent_k=2*b/(w-b))
    return result


def one(nx,nz,holes,seed):
    z,k,_,_=depth_inputs(nz)
    L=10.;dz=L/nz
    box,q=point_sheet(nx,nz,holes,seed)
    shape=lambda ch:intensity(field(L,ch),z)
    g=np.stack([shape(ch) for ch in PAIR])
    g/=g.mean(axis=1,keepdims=True)
    c=np.stack([shape(ch) for ch in DETECTIONS])
    c/=c.mean(axis=1,keepdims=True)
    delta=np.zeros((3,2,2)); effective=np.zeros_like(delta); averaged=np.zeros_like(delta)
    qeff=None
    max_res=0.
    for i,s in enumerate(READOUT):
        for j,det in enumerate(c):
            h,res=solve_3d(k[:,None,None]+q,det,dz,box/nx,20.,s)
            max_res=max(res,max_res)
            avg=h.mean(axis=(1,2))
            if qeff is None:
                qeff=(q*h).mean(axis=(1,2))/avg
            ref=solve_1d(k,det,dz,s)
            delta[i,:,j]=g @ (ref-avg)/nz
            effective[i,:,j]=g @ (ref-solve_1d(k+qeff,det,dz,s))/nz
            averaged[i,:,j]=g @ (ref-solve_1d(k+q.mean(axis=(1,2)),det,dz,s))/nz
    np.testing.assert_allclose(effective[0,:,0],delta[0,:,0],atol=2e-10,rtol=0)
    return dict(nx=nx,nz=nz,holes=holes,seed=seed,residual=max_res,deficit=delta.tolist(),
                effective_1d=effective.tolist(),mean_rate_1d=averaged.tolist(),qeff=qeff.tolist(),
                **summary(delta))


def atomic_json(path,data):
    tmp=path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data,allow_nan=False,separators=(",",":"))+"\n")
    os.replace(tmp,path)


def aggregate(rows):
    n=len(rows)
    raw=np.stack([r["deficit"] for r in rows])
    signals=raw.mean(axis=0)
    ratio=signals[:,1,0]/signals[:,0,0]
    paired=(raw[:,:,1,0]-ratio*raw[:,:,0,0])/signals[:,0,0]
    rel_se=paired.std(axis=0,ddof=1)/np.sqrt(n)/ratio if n>1 else np.ones(3)
    widths=[]
    for label in ("common_D20","held_compatible"):
        p=sum(r[label] for r in rows)/n
        half=1.96*np.sqrt(p*(1-p)/n+1.96**2/(4*n**2))/(1+1.96**2/n)
        widths.append(half)
    return dict(n=n,relative_SE=rel_se.tolist(),Wilson_halfwidths=widths,
                event_counts=[sum(r[k] for r in rows) for k in ("development","common_D20","held_compatible")],
                pooled=summary(signals),pooled_effective=summary(np.mean([r["effective_1d"] for r in rows],axis=0)),
                max_effective_1d_absolute_difference=float(np.max(abs(signals-np.mean([r["effective_1d"] for r in rows],axis=0)))),
                max_residual=max(r["residual"] for r in rows))


def run_group(nx,nz,holes,cap,deadline):
    from . import lateral_sheet
    from . import pulse_ratio
    dependencies=[Path(__file__),Path(lateral_sheet.__file__),Path(pulse_ratio.__file__),
                  RUN/"lateral-protocol.md",RUN.parent.parent/"quench-pump-bounds/nonlocal.json"]
    fingerprint=hashlib.sha256(b"".join(p.read_bytes() for p in dependencies)).hexdigest()
    path=RUN/f"lateral-{holes}-{nx}-{nz}.json"
    data=json.loads(path.read_bytes()) if path.exists() else dict(fingerprint=fingerprint,records=[])
    if data["fingerprint"]!=fingerprint:
        raise ValueError("Existing sample run belongs to different inputs")
    rows=data["records"]
    for i in range(len(rows),cap):
        if time.time()>=deadline:break
        if i>=16 and i%16==0:
            agg=aggregate(rows)
            if max(agg["Wilson_halfwidths"])<=.05 and max(agg["relative_SE"])<=.000625:break
        rows.append(one(nx,nz,holes,FIRST_SEED+i))
        if len(rows)%4==0:
            atomic_json(path,data)
    if rows:
        data["summary"]=aggregate(rows)
        atomic_json(path,data)
        print(path.name,data["summary"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--representative",action="store_true")
    p.add_argument("--group",type=int,choices=(64,256),default=64)
    p.add_argument("--cap",type=int,default=384)
    p.add_argument("--deadline",type=float,default=float("inf"))
    args=p.parse_args()
    if args.representative:
        rows=[one(x,z,h,seed) for x,z,h,seed in [(49,24,64,20261201),(65,48,64,20261201),
                                                   (97,24,256,FIRST_SEED),(115,48,256,FIRST_SEED)]]
        atomic_json(RUN/"lateral-representatives.json",rows)
        print([(r["holes"],r["nx"],r["ratio"],r["log_cross"],r["apparent_D"]) for r in rows])
    else:
        run_group(49 if args.group==64 else 97,24,args.group,args.cap,args.deadline)
