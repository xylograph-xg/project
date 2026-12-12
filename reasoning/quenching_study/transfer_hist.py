"""Full two-pump/two-detector PL transfer on the 3-D sheet and competing local depth models."""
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
from scipy.linalg import eigh_tridiagonal
from scipy.optimize import least_squares
from scipy.sparse import diags,eye,kron

from .lateral_sheet import depth_inputs,point_sheet
from .same_film import RUN,field,intensity
from .same_film_lateral import DETECTIONS,PAIR,atomic_json

BEAMS=(*PAIR,(450,30))
TIME=np.linspace(0,5,101)
BOX=RUN/"transfer"


def channels(n):
    z,k,_,_=depth_inputs(n)
    def profiles(choices):
        p=np.stack([intensity(field(10.,ch),z) for ch in choices])
        return p/p.mean(axis=1,keepdims=True)
    return k,profiles(BEAMS),profiles(DETECTIONS)


def gates(lam):
    ev=np.exp(-lam[:,None]*TIME)
    return np.c_[-np.diff(ev,axis=1),ev[:,-1]]/lam[:,None]


class Local:
    def __init__(self,n,beams=(0,1,2),detectors=(0,1)):
        self.k,g,c=channels(n)
        self.g=g[list(beams)]
        self.c=c[list(detectors)]
        self.grad=np.full(n,2/(10/n)**2)
        self.grad[[0,-1]]/=2
        self.edge=-np.ones(n-1)/(10/n)**2
        self.n=n

    def response(self,D,q):
        lam,v=eigh_tridiagonal(self.k+q+self.grad*D,self.edge*D)
        weights=(self.g@v)[:,None,:]*(self.c@v)[None,:,:]/self.n
        return weights@gates(lam)

    def normalized(self,D,q):
        ref=self.response(D,0)
        return np.stack([ref,self.response(D,q)])/ref.sum(axis=-1)[None,:,:,None]


def operator(q,box):
    nz,nx,_=q.shape
    k,_,_=channels(nz)
    az,ax=20/(10/nz)**2,20/(box/nx)**2
    diag=np.full(nz,2*az)
    diag[[0,-1]]-=az
    depth=diags([np.full(nz-1,-az),diag,np.full(nz-1,-az)],[-1,0,1])
    lat=diags([-ax,-ax,2*ax,-ax,-ax],[-nx+1,-1,0,1,nx-1],shape=(nx,nx))
    return (kron(depth,eye(nx**2))+kron(eye(nz),kron(lat,eye(nx))+kron(eye(nx),lat))
            +diags((q+k[:,None,None]).ravel())).tocsr()


def truth(nx,nz,holes,seed,steps):
    path=BOX/f"sheet-{nx}-{nz}-{holes}-{seed}-{steps}.npz"
    if path.exists():
        with np.load(path) as f:
            return f["obs"],f["mean_q"],float(f["truncation"])
    box,q=point_sheet(nx,nz,holes,seed)
    op=operator(q,box)
    k,g,c=channels(nz)
    def krylov(det):
        force=np.repeat(det,nx**2)
        norm=np.linalg.norm(force)
        vec=force/norm
        last=np.zeros_like(vec)
        aa=[];bb=[];left=[]
        for _ in range(steps):
            left.append(g@vec.reshape(nz,-1).sum(axis=1)*norm/len(force))
            v=op@vec
            if bb:v-=bb[-1]*last
            a=vec@v
            v-=a*vec
            b=np.linalg.norm(v)
            aa.append(a);bb.append(b)
            last,vec=vec,v/b
        def histogram(m):
            lam,U=eigh_tridiagonal(aa[:m],bb[:m-1])
            weight=(np.array(left[:m]).T@U)*U[0]
            return weight@gates(lam)
        return histogram(steps),histogram(steps*2//3)
    values=[krylov(det) for det in c]
    ref=Local(nz).response(20.,0.)
    data=np.stack([v[0] for v in values],axis=1)
    coarse=np.stack([v[1] for v in values],axis=1)
    err=np.max(abs(data-coarse)/ref.sum(axis=-1)[:,:,None])
    if np.min(data)<=0 or err>3e-8:raise ArithmeticError((np.min(data),err))
    obs=np.stack([ref,data])/ref.sum(axis=-1)[None,:,:,None]
    temp=path.with_suffix(".tmp.npz")
    np.savez_compressed(temp,obs=obs,mean_q=q.mean(axis=(1,2)),truncation=err)
    os.replace(temp,path)
    return obs,q.mean(axis=(1,2)),err


def select(arr,training):
    if training=="A":return arr[:,:2,:1]
    if training=="B":return arr[:,:2,:]
    raise ValueError(training)


def scores(pred,obs):
    dist=np.sum((np.sqrt(pred)-np.sqrt(obs))**2,axis=(0,-1))
    def result(d):
        info=float(np.sum(d))
        required=-np.log(1-.9**2)/info if info else None
        return dict(sqrt_distance_sq=info,per_pair_N=required,total_reference_N=required*d.size if info else None)
    return dict(development_A=result(dist[:2,:1]),development_B=result(dist[:2]),
                both_collectors_all_beams=result(dist),held_detector=result(dist[:2,1:]),
                held_beam=result(dist[2:]),per_pair=dist.tolist())


def edges(n,level):
    old=np.array([0,1,2,3,5,8,12,17,21,24])*n//24
    if level>0:
        pieces=[np.linspace(a,b,2**level+1).round().astype(int) for a,b in zip(old,old[1:])]
        old=np.unique(np.concatenate(pieces))
    return old


def fit_case(obs,mean_q,training,dcase,mono,n,level,budget,start):
    basis=Local(n,(0,1),(0,) if training=="A" else (0,1))
    widths=np.diff(edges(n,level))
    target=select(obs,training)
    if start is None:
        old=mean_q
        D0=20.
    else:
        old=np.array(start["q"]);D0=start["D"]
    qfull=np.interp((np.arange(n)+.5)/n,(np.arange(len(old))+.5)/len(old),old)
    q=np.array([np.mean(x) for x in np.split(qfull,np.cumsum(widths)[:-1])])
    if mono:q=np.maximum(0,np.r_[np.maximum.accumulate(q[::-1])[::-1],0][:-1]-
                         np.r_[np.maximum.accumulate(q[::-1])[::-1][1:],0])
    dl,du={"fixed":(20.,20.),"calibrated":(17.,23.41),"free":(.5,100.)}[dcase]
    x0=q if dl==du else np.r_[q,np.clip(D0,dl,du)]
    lb=np.zeros_like(x0);ub=np.full_like(x0,200.)
    if dl!=du:lb[-1]=dl;ub[-1]=du

    def unpack(x):
        values=x if dl==du else x[:-1]
        if mono:values=np.cumsum(values[::-1])[::-1]
        return np.repeat(values,widths),dl if dl==du else x[-1]

    def residual(x):
        rates,D=unpack(x)
        pred=basis.normalized(D,rates)
        return (np.sqrt(pred)-np.sqrt(target)).ravel()*1000

    opt=least_squares(residual,np.clip(x0,lb,ub),bounds=(lb,ub),max_nfev=budget,
                      ftol=3e-11,xtol=1e-11,gtol=1e-10,x_scale="jac")
    q,D=unpack(opt.x)
    return dict(D=D,q=q.tolist(),converged=bool(opt.success),nfev=opt.nfev,nz=n,level=level,
                budget=budget,training=training,D_case=dcase,monotone=mono,
                development_information=float(np.sum((opt.fun/1000)**2)))


def run(args):
    BOX.mkdir(parents=True, exist_ok=True)
    inputs=[Path(__file__),RUN/"transient-transfer-protocol.md",RUN.parent.parent/"quench-pump-bounds/nonlocal.json"]
    signature=hashlib.sha256(b"".join(f.read_bytes() for f in inputs)).hexdigest()
    if args.population=="representative":
        obs,q,e=truth(65,48,64,20261201,390)
        c,_,ce=truth(49,24,64,20261201,240)
        compare=float(np.max(abs(obs-c)))
    else:
        # Pool intensities across whole sheets before fitting local alternatives. The
        # unquenched references are identical because the optical stack is unchanged.
        rows=[truth(97,24,256,83601+i,320) for i in range(args.seeds)]
        obs=np.mean([r[0] for r in rows],axis=0)
        q=np.mean([r[1] for r in rows],axis=0)
        e=max(r[2] for r in rows);compare=None
    name=f"{args.population}-{args.seeds if args.population=='ensemble' else 1}"
    path=BOX/f"fits-{name}.json"
    data=json.loads(path.read_bytes()) if path.exists() else dict(signature=signature,models={},
                                                        krylov=e,coarse_grid_max_bin_difference=compare)
    if data['signature']!=signature:raise ValueError("Conflicting input fingerprints in fitted records")
    models=data["models"]
    # Fix a bank of models using development scores only, keeping evaluation per stage separate.
    for level in range(args.depth+1):
        for training in ("A","B"):
            for dcase in ("fixed","calibrated","free"):
                for mono in (True,False):
                    key=f"{level}-{training}-{dcase}-{int(mono)}"
                    if key in models:continue
                    if time.time()>=args.deadline:break
                    n=(96,96,144)[level]
                    previous=models.get(f"{level-1}-{training}-{dcase}-{int(mono)}")
                    candidates=[prev for prev in (previous,models.get(f"{level}-{training}-fixed-{int(mono)}"),
                                models.get(f"{level}-{training}-{dcase}-1") if not mono else None)
                                if prev is not None]
                    start=min(candidates,key=lambda x:x["development_information"]) if candidates else None
                    models[key]=fit_case(obs,q,training,dcase,mono,n,level,(140,220,280)[level],start)
                    atomic_json(path,data)
        if time.time()>=args.deadline:break
    evaluated=[]
    for key,m in models.items():
        pred=Local(m["nz"]).normalized(m["D"],m["q"])
        evaluated.append(dict(key=key,**scores(pred,obs)))
    result=dict(models=evaluated,krylov=e,grid=compare,mean_rate=scores(Local(len(q)).normalized(20.,q),obs))
    atomic_json(BOX/f"heldout-{name}.json",result)
    print(name,len(models),"truncation",e,"mesh",compare,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--population",choices=("representative","ensemble"),default="representative")
    p.add_argument("--seeds",type=int,default=16)
    p.add_argument("--depth",type=int,choices=(0,1,2),default=2)
    p.add_argument("--deadline",type=float,default=float("inf"))
    run(p.parse_args())
