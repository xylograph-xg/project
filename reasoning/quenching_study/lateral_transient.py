"""Compare the entire pulse histogram to admissible single-depth models with unknown D."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import json

import numpy as np
from scipy.linalg import eigh_tridiagonal
from scipy.optimize import least_squares
from scipy.sparse import diags, eye, kron

from quenching_bounds import ETL, optical_constants, pump
from .lateral_sheet import OUT, depth_inputs, point_sheet

EDGES=np.linspace(0.,10.,101)
ANGLES=(45,0)


def channels(nz,angles=ANGLES):
    z,k,c,_=depth_inputs(nz)
    nk=optical_constants()[405]
    p=np.array([pump(nk,405,angle,ETL[0],z) for angle in angles])
    return k,c,p


def histogram(lam,weight,edges=EDGES):
    # Last bin collects all photons beyond the finite last boundary.
    decay=np.exp(-lam[:,None]*edges)
    integrated=np.c_[-np.diff(decay,axis=1),decay[:,-1]]/lam[:,None]
    data=weight@integrated
    if data.min()<=0:
        raise ValueError("Invalid nonpositive photon bin")
    return data


def line_spectrum(k,c,p,diffusion,q):
    az=diffusion/(10/len(k))**2
    diag=k+q+2*az
    diag[[0,-1]]-=az
    lam,vec=eigh_tridiagonal(diag,np.full(len(k)-1,-az))
    return lam,(p@vec)*(vec.T@c)/len(k)


def sheet_spectrum(nx,nz,holes,seed,steps,angles=ANGLES):
    k,c,p=channels(nz,angles)
    length,q=point_sheet(nx,nz,holes,seed)
    dz=20/(10/nz)**2
    dx=20/(length/nx)**2
    diag=np.full(nz,2*dz)
    diag[[0,-1]]-=dz
    lz=diags([np.full(nz-1,-dz),diag,np.full(nz-1,-dz)],[-1,0,1])
    lx=diags([-dx,-dx,2*dx,-dx,-dx],[-nx+1,-1,0,1,nx-1],shape=(nx,nx))
    op=(kron(lz,eye(nx**2))+kron(eye(nz),kron(lx,eye(nx))+kron(eye(nx),lx))
        +diags((q+k[:,None,None]).ravel())).tocsr()
    detector=np.repeat(c,nx**2)
    norm=np.linalg.norm(detector)
    basis=detector/norm
    previous=np.zeros_like(basis)
    alpha,beta,observable=[],[],[]
    for _ in range(steps):
        observable.append(p@basis.reshape(nz,-1).sum(axis=1)*norm/op.shape[0])
        y=op@basis
        if beta:
            y-=beta[-1]*previous
        a=basis@y
        y-=a*basis
        b=np.linalg.norm(y)
        alpha.append(a)
        beta.append(b)
        previous,basis=basis,y/b
    def spectrum(m):
        lam,vec=eigh_tridiagonal(alpha[:m],beta[:m-1])
        w=(np.array(observable[:m]).T@vec)*vec[0]
        return lam,w
    return spectrum


def synthetic(nx,nz,steps,holes=64,seed=20261201,angles=ANGLES):
    k,c,p=channels(nz,angles)
    spectrum=sheet_spectrum(nx,nz,holes,seed,steps,angles)
    lam,w=spectrum(steps)
    qhist=histogram(lam,w)
    coarse=histogram(*spectrum(steps*2//3))
    base=histogram(*line_spectrum(k,c,p,20.,np.zeros(nz)))
    b0=base.sum(axis=1)
    true=np.r_[qhist/b0[:,None],base/b0[:,None]]
    coarse_err=np.max(abs(qhist-coarse)/b0[:,None])
    if coarse_err>3e-8:
        raise ValueError(f"Krylov truncation {coarse_err}")
    return true,dict(krylov_bin_stability=coarse_err,steps=steps,
                     yields=(qhist.sum(axis=1)/b0).tolist(),
                     mean_times=((w@(1/lam**2))/qhist.sum(axis=1)).tolist())


def fit_models(truth,nz,start,budget=120):
    k,c,p=channels(nz)
    groups=np.array([0,1,2,3,5,8,12,17,21,24])*nz//24
    def predict(x,widths,edges=EDGES):
        q=np.repeat(x[:-1],widths)
        b0=line_spectrum(k,c,p,x[-1],np.zeros_like(q))
        baseline=histogram(*b0,edges=edges)
        quenched=histogram(*line_spectrum(k,c,p,x[-1],q),edges=edges)
        norm=b0[1]@(1/b0[0])
        return np.r_[quenched/norm[:,None],baseline/norm[:,None]]
    widths=np.diff(groups)
    def summary(x):
        pred=predict(x,widths)
        diff=np.sqrt(pred)-np.sqrt(truth)
        s=np.sum(diff**2)
        return dict(diffusion=x[-1],q=x[:-1].tolist(),hellinger_sum=s,
                    required_N0=-np.log(1-.9**2)/s,per_trace=np.sum(diff**2,axis=1).tolist(),
                    max_bin_absolute_difference=np.max(abs(pred-truth)))
    initial=np.r_[start["rates"],start["diffusion"]]
    def residual(x):
        return (np.sqrt(predict(x,widths))-np.sqrt(truth)).ravel()*1e4
    opt=least_squares(residual,initial,bounds=(np.r_[np.zeros(len(widths)),1.],
                      np.r_[np.full(len(widths),100.),100.]),max_nfev=budget,
                      ftol=1e-11,xtol=1e-11,gtol=1e-11)
    best=summary(opt.x)
    # Delay all true photon arrival times by 1 ns relative to the instrument reference.
    # The first physical bin starts at t=0; arrivals from [-delta,0) have zero intensity.
    delay_edges=np.maximum(0,EDGES-.001)
    delayed=predict(opt.x,widths,edges=delay_edges)
    ideal=predict(opt.x,widths)
    return dict(initial=summary(initial),fitted=best,edges_nm=(groups*10/nz).tolist(),
                evaluations=opt.nfev,converged=opt.success,
                delay_1ns_hellinger_sum=np.sum((np.sqrt(delayed)-np.sqrt(ideal))**2))


def main(nx,nz,steps,fit_nz,budget):
    if fit_nz<24 or fit_nz%24:
        raise ValueError("Use a depth mesh divisible by 24 for the alternative.")
    truth,metadata=synthetic(nx,nz,steps)
    previous=json.loads((OUT/"diffusion-checks.json").read_bytes())
    start=next(m for m in previous["models"] if m["diffusion"]==10.)
    return dict(synthetic=dict(nx=nx,nz=nz,holes=64,seed=20261201,**metadata),
                fit_nz=fit_nz,edges_us=EDGES.tolist(),truth=truth.tolist(),
                comparison=fit_models(truth,fit_nz,start,budget))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--nx",type=int,default=49)
    p.add_argument("--nz",type=int,default=24)
    p.add_argument("--steps",type=int,default=220)
    p.add_argument("--fit-nz",type=int,default=72)
    p.add_argument("--budget",type=int,default=120)
    a=p.parse_args()
    out=main(a.nx,a.nz,a.steps,a.fit_nz,a.budget)
    (OUT/f"transient-{a.nx}-{a.nz}-{a.fit_nz}.json").write_text(json.dumps(out,indent=2)+"\n")
    print(out["synthetic"],out["comparison"])
