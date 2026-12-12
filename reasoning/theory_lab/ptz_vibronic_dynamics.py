"""Finite-basis spectral propagation for the 2016 three-mode PTZ-DBTO2 spin-vibronic Hamiltonian."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from research_paths import RESEARCH
import time

import numpy as np
from scipy.linalg import eigh

RUN = RESEARCH / "triplet-ptz-vibronics"
MODES = np.array([13.60,173.65,422.60])
CM_PER_EV=8065.54393735
ANGULAR_PS=2*np.pi*.0299792458
KB_CM=0.69503480049
WINDOWS=[(10.,100.),(100.,250.),(250.,500.)]
COUPLING=np.array([67.02,91.71,79.04])
CASES={'base':(.07,.10,.2,COUPLING),'no_hfi':(.07,.10,0.,COUPLING),
       'no_nac':(.07,.10,.2,np.zeros(3)),'gap_half':(.035,.05,.2,COUPLING),
       'nac_110':(.07,.10,.2,np.array([73.73,100.90,86.95]))}


def bare_basis(cut,soft=None):
    dims=np.floor(cut/MODES).astype(int)+1
    if soft: dims[0]=min(dims[0],soft)
    grid=np.indices(dims).reshape(3,-1).T
    energy=grid@MODES
    kept=energy<=cut+1e-9
    return grid[kept],energy[kept]


def make_hamiltonian(states,energies,case):
    gapct,gaps,hfi,lam=CASES[case]
    n=len(energies)
    h=np.zeros((3*n,3*n),order='F')
    pop=np.arange(n)
    diag=np.tile(energies,3)+np.repeat(np.array([0.,gapct,gaps])*CM_PER_EV,n)
    np.fill_diagonal(h,diag)
    h[pop,2*n+pop]=h[2*n+pop,pop]=2.
    h[n+pop,2*n+pop]=h[2*n+pop,n+pop]=hfi
    where={tuple(v):i for i,v in enumerate(states)}
    for mode,scale in enumerate(lam):
        if scale==0:continue
        increment=np.eye(3,dtype=int)[mode]
        src=[];dst=[]
        for i,v in enumerate(states):
            other=where.get(tuple(v+increment))
            if other is not None:src.append(i);dst.append(other)
        src=np.array(src,dtype=int);dst=np.array(dst,dtype=int)
        vals=scale*np.sqrt((states[src,mode]+1)/2)
        h[src,n+dst]=h[n+dst,src]=vals
        h[dst,n+src]=h[n+src,dst]=vals
    return h


def reference(case):
    z=json.loads((RUN/'S2-curves.json').read_bytes())[case]
    early=z['early']
    time_ps,pop=(np.array(z['full'][key]) for key in ('time_ps','population'))
    areas=[]
    for a,b in WINDOWS:
        inner=(time_ps>a)&(time_ps<b)
        x=np.r_[a,time_ps[inner],b]; y=np.r_[np.interp(a,time_ps,pop),pop[inner],np.interp(b,time_ps,pop)]
        areas.append(np.trapezoid(y,x)/(b-a))
    return np.array(early['time_ps']),np.array(early['population']),np.array(areas)


def evolve(cut,soft,case,temps):
    states,e=bare_basis(cut,soft)
    n=len(e); energies=e.copy()
    h=make_hamiltonian(states,e,case)
    t,observed,areas=reference(case)
    diag_norm=np.sum(h[:n,n:2*n]**2,axis=1)
    ev,U=eigh(h,driver='evd',overwrite_a=True,check_finite=False)
    del h
    ev=ev*ANGULAR_PS
    angles=ev[:,None]*t
    cos_t=np.cos(angles);sin_t=np.sin(angles)
    temps=np.array(temps); partitions=[]; weights=[]
    for T in temps:
        if T==0:
            w=(e==0).astype(float);part=1.
        else:
            w=np.exp(-e/(KB_CM*T));part=w.sum()*np.prod(-np.expm1(-MODES/(KB_CM*T)));w/=w.sum()
        weights.append(w);partitions.append(part)
    nt=len(temps); curves=np.zeros((nt,2,len(t))); avgs=np.zeros((nt,2,len(WINDOWS))); diag_avg=np.zeros((nt,2))
    # Form blocks of the population projectors in the energy eigenbasis. All
    # directions use the same real eigenvectors, and no time interpolation of
    # rapid phase differences is needed for the late-window integrals.
    for start in range(0,len(ev),192):
        rows=slice(start,min(start+192,len(ev)))
        target=[U[sl,rows].T@U[sl,:] for sl in (slice(n,2*n),slice(2*n,3*n))]
        gaps=ev[rows,None]-ev[None,:]
        kernels=[np.cos(gaps*(a+b)/2)*np.sinc(gaps*(b-a)/(2*np.pi)) for a,b in WINDOWS]
        for ti,w in enumerate(weights):
            init=(U[:n,rows].T*w)@U[:n,:]
            for idx,measurement in enumerate(target):
                W=init*measurement
                curves[ti,idx]+=(cos_t[rows]*(W@cos_t)+sin_t[rows]*(W@sin_t)).sum(axis=0)
                avgs[ti,idx]+=[np.sum(W*kernel) for kernel in kernels]
                diag_avg[ti,idx]+=np.trace(W[:,rows])
    assert np.max(abs(curves[:,:,0]))<2e-10
    assert curves.min()>-1e-9 and curves.sum(axis=1).max()<1+1e-9
    data={}
    for i,T in enumerate(temps):
        row=dict(retained_bare_thermal_mass=partitions[i],CT_initial_t2_per_ps2=(weights[i]@diag_norm)*ANGULAR_PS**2,
                 CT=curves[i,0].tolist(),S=curves[i,1].tolist(),CT_window=avgs[i,0].tolist(),
                 S_window=avgs[i,1].tolist(),energy_dephased_CT_S=diag_avg[i].tolist())
        if T==300:
            residual=curves[i,0]-observed
            row.update(reference_early_rms=float(np.mean(residual**2)**.5),reference_early_max=float(abs(residual).max()),
                       reference_late_mean_difference=(avgs[i,0]-areas).tolist(),reference_late_means=areas.tolist())
        data[str(int(T))]=row
    return dict(dimension=len(ev),temperature=data,time_ps=t.tolist(),windows_ps=WINDOWS,
                vibrational_cut_cm=cut,soft_basis=soft,case=case)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('case',choices=CASES)
    parser.add_argument('cut',type=int)
    parser.add_argument('--soft',type=int)
    parser.add_argument('--temps',nargs='+',type=int,default=[300])
    args=parser.parse_args()
    digest=sha256(Path(__file__).read_bytes()+(RUN/'S2-curves.json').read_bytes()).hexdigest()[:16]
    dest=RUN/'spectral'/digest
    dest.mkdir(exist_ok=True,parents=True)
    path=dest/('%s_%d_%s_%s.json'%(args.case,args.cut,args.soft or 'all','-'.join(map(str,args.temps))))
    if path.exists():
        assert json.loads(path.read_bytes())['case']==args.case
    else:
        started=time.monotonic();out=evolve(args.cut,args.soft,args.case,args.temps)
        out['seconds']=time.monotonic()-started
        temp=path.with_suffix('.part')
        temp.write_text(json.dumps(out,indent=2,allow_nan=False)+'\n');temp.replace(path)
    out=json.loads(path.read_bytes())
    print(path.name,out['dimension'],round(out['seconds'],1),out['temperature'].get('300',{}).get('reference_early_rms'),flush=True)
