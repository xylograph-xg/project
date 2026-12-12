"""Dose-response of laterally resolved nonlocal sheets from one Krylov projection per geometry."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.fft import dct,idct,rfft2,irfft2
from scipy.linalg import eigh_tridiagonal
from scipy.special import kv

from quenching_charge import SHEETS
from .lateral_sheet import solve_1d,solve_3d
from .pulse_ratio import PAIR
from .same_film import RUN,DETECT,field,intensity
from .same_film_lateral import atomic_json
from .sheet_thickness import parameters,inputs

ROOT=RUN/'sheet-inversion'
NX={64:49,256:97,1024:193}
AMAX=4.


@lru_cache(maxsize=3)
def static(holes,L,nz,offset):
    nx=NX[holes];sigma=.01*SHEETS[0];box=np.sqrt(holes/sigma)
    z=(np.arange(nz)+.5)*L/nz
    gap=offset+z
    mean=np.pi*sigma*parameters()['dipole_coeff_nm6_us']/(2*gap**4)
    kx,ky=np.fft.fftfreq(nx)*nx,np.fft.rfftfreq(nx)*nx
    kg=2*np.pi/box*np.hypot(kx[:,None],ky)[None,:,:]*gap[:,None,None]
    mask=kg>0;kernel=np.ones_like(kg)
    kernel[mask]=.5*kg[mask]**2*kv(2,kg[mask])
    return z,box,kx,ky,kernel*(nx**2/holes)*mean[:,None,None]


def sheet(holes,L,nz,offset,seed):
    z,box,kx,ky,kern=static(holes,L,nz,offset)
    phases=np.random.default_rng(seed).uniform(0,2*np.pi,size=(2,holes))
    structure=np.exp(-1j*kx[:,None]*phases[0])@np.exp(-1j*phases[1,:,None]*ky)
    nx=NX[holes]
    q=irfft2(kern*structure,s=(nx,nx),axes=(1,2))
    if q.min()<0:raise ValueError("Spatial cutoff insufficient")
    return z,box,q


def modes_response(lam,w,alpha):
    return np.asarray(w)@(alpha/(1+alpha*np.asarray(lam)))


def projected(L,D,z,q,box,check=False):
    nz,nx,_=q.shape;dz=L/nz;dz_equiv=dz*np.sqrt(20/D)
    g=np.stack([intensity(field(L,ch),z) for ch in PAIR])
    c=intensity(field(L,DETECT),z)
    k=np.ones(nz);hc=solve_1d(k,c,dz_equiv)
    ng=np.array([solve_1d(k,p,dz_equiv) for p in g])
    base=(g@hc)*nx**2
    normg=np.sqrt(ng**2@q.sum(axis=(1,2)))
    sq=np.sqrt(q)
    start=sq*hc[:,None,None]
    beta0=np.linalg.norm(start)
    v=start/beta0
    freq=np.sin(np.pi*np.arange(nx)/nx)**2
    mass=(1+4*(D/dz**2)*np.sin(np.pi*np.arange(nz)/(2*nz))[:,None,None]**2
          +4*(20/(box/nx)**2)*(freq[:,None]+freq[None,:nx//2+1]))
    def apply(u):
        modes=dct(u,type=2,axis=0,norm='ortho')
        xy=rfft2(modes,axes=(1,2))
        tmp=irfft2(xy/mass,s=(nx,nx),axes=(1,2))
        return idct(tmp,type=2,axis=0,norm='ortho')
    diag=[];off=[];dots=[];prev=0.
    for j in range(70):
        src=sq*v
        dots.append(ng@src.sum(axis=(1,2)))
        w=sq*apply(src)-prev
        a=float(np.vdot(v,w));diag.append(a)
        w-=a*v
        beta=np.linalg.norm(w)
        if j>=7 and (j+1)%4==0:
            lam,U=eigh_tridiagonal(diag,off)
            if min(lam)<-1e-10:raise ArithmeticError("Loss operator not positive")
            gm=abs((U[-1]*U[0])@(1/(1+AMAX*lam)))
            bound=AMAX**2*gm*beta*beta0*max(normg/base)
            if bound<1e-8:break
        prev=beta*v;v=w/beta;off.append(beta)
    else:raise ArithmeticError("Krylov response failed to converge")
    weights=((np.array(dots).T@U)*U[0])*beta0/base[:,None]
    entry=dict(lam=lam.tolist(),w=weights.tolist(),alpha4_error_bound=bound)
    if check:
        errors=[]
        for alpha in (.5,1.,4.):
            h,res=solve_3d(1+alpha*q,c,dz_equiv,box/nx,20.,0.)
            exact=g@(hc-h.mean(axis=(1,2)))/(g@hc)
            errors.append(max(abs(modes_response(lam,weights,alpha)-exact)))
        if max(errors)>1.1e-8:raise ArithmeticError(errors)
        entry['direct_checks']=errors
    return entry


def generate(holes,count,stage):
    ROOT.mkdir(exist_ok=True)
    signature=hashlib.sha256(b''.join(p.read_bytes() for p in [Path(__file__),RUN/'sheet-inversion-protocol.md',
         RUN.parent.parent/'quench-pump-bounds/nonlocal.json'])).hexdigest()
    if stage=='nominal':cells=[(L,0.,0) for L in (5,10,15)]
    elif stage=='thickness':cells=[(L,d,0) for d in (-.1,.1) for L in (5,10,15)]
    else:cells=[(L,d,g) for d in (0.,-.1,.1) for g in (-1,1) for L in (5,10,15)]
    for nominal,dL,dg in cells:
        L=nominal+dL;g=parameters()['sheet_offset_nm']+dg;nz=round(48*nominal/10)
        path=ROOT/f'sheet-{holes}-{nominal}-{round(10*dL)}-{dg}.json'
        obj=json.loads(path.read_bytes()) if path.exists() else dict(signature=signature,holes=holes,
            nominal=nominal,L=L,offset=g,offset_shift=dg,nz=nz,records=[])
        if signature!=obj['signature']:raise ArithmeticError("Changed configuration")
        for i in range(len(obj['records']),count):
            seed=1200000+nominal*10000+i
            z,box,q=sheet(holes,L,nz,g,seed)
            direct_check=i==0 and dL==0 and dg==0
            row=dict(seed=seed,models={str(D):projected(L,D,z,q,box,check=direct_check) for D in (20,40)})
            if direct_check:
                _,old=inputs(nominal,NX[holes],48,holes,seed)
                row['archived_generator_max_error']=float(np.max(abs(old-q)))
                if row['archived_generator_max_error']>2e-11:raise ArithmeticError("Point sheet differs")
            obj['records'].append(row)
            atomic_json(path,obj)
        print(path.name,len(obj['records']),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--holes',type=int,required=True,choices=tuple(NX))
    p.add_argument('--count',type=int,required=True)
    p.add_argument('--stage',choices=('nominal','thickness','offset'),required=True)
    args=p.parse_args();generate(args.holes,args.count,args.stage)
