"""Equilibrated triplet spectra for the published three-mode PTZ-DBTO2 Hamiltonian.

Triplet-triplet mixing is diagonalized exactly in each retained oscillator basis.
Constant spin-orbit and hyperfine elements enter to second order in spin transfer.
Coordinates, gaps, line widths and coupling matrix elements use wavenumbers.
"""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
import fcntl
from hashlib import sha256
import json
from math import pi
from pathlib import Path
import time

import numpy as np
from scipy.linalg import eigh
from scipy.signal import fftconvolve

from theory_lab import ptz_vibronic_dynamics as model

RUN=model.RUN
WIDTHS=(1.,5.,10.,50.,200.)
TEMPERATURES=(80.,160.,300.,400.)
RATE_FACTOR=2*pi*model.ANGULAR_PS*1e12
HTR=np.array([2.,.2])


def potential(gap,coupling):
    strength=float(np.sum(coupling**2/model.MODES))
    spin_gap=gap/2
    mix=np.sqrt(max(0.,strength**2-spin_gap**2))
    q=(coupling/model.MODES)*(mix/strength) if strength>0 else np.zeros(3)
    curvature=np.diag(model.MODES)-2*np.outer(coupling,coupling)/gap
    return dict(strength_cm=strength,instability_ratio=2*strength/gap,minimizer_q=q.tolist(),
                barrier_cm=(max(0.,strength-spin_gap)**2/(2*strength) if strength>0 else 0.),
                lower_surface_CT_fraction_at_minimum=(1-spin_gap/strength)/2 if mix>0 else 0.,
                min_curvature_cm=float(np.linalg.eigvalsh(curvature).min()))


def sectors(states,energies,gap,coupling):
    n=len(energies)
    dims=states.max(axis=0)+1
    index=np.full(dims,-1,dtype=int);index[tuple(states.T)]=np.arange(n)
    parity=states.sum(axis=1)%2
    hops=[]
    for i,val in enumerate(coupling):
        s=np.where(states[:,i]+1<dims[i])[0]
        nxt=states[s].copy();nxt[:,i]+=1
        dst=index[tuple(nxt.T)];ok=dst>=0
        s=s[ok];t=dst[ok]
        hops.append((s,t,val*np.sqrt((states[s,i]+1)/2)))
    for p in (0,1):
        ct=(parity!=p)
        h=np.zeros((n,n),order='F');np.fill_diagonal(h,energies+gap*ct)
        for s,t,v in hops:h[s,t]=h[t,s]=v
        ev,U=eigh(h,driver='evd',overwrite_a=True,check_finite=False)
        yield ct,ev,U


def spectral_bins(cut,soft,gap,coupling,step,temps=TEMPERATURES):
    states,energies=model.bare_basis(cut,soft)
    # Bounds on the line detunings by a row-norm bound on the internal mixing.
    off=float(np.sum(abs(coupling)*2*np.sqrt((states.max(axis=0)+1)/2)))
    low=int(np.floor(min(-1200.,-off-energies.max())/step))-2
    high=int(np.ceil(max(2200.,energies.max()+gap+off)/step))+2
    nb=high-low+1
    hist=np.zeros((len(temps),2,2,nb))
    temps=np.array(temps)
    ps=np.exp(-energies[None,:]/(model.KB_CM*temps[:,None]))
    Zs=ps.sum(axis=1)
    Zt=np.zeros(len(temps))
    pLE=np.zeros(len(temps))
    # Hold a common offset for both parity partition functions to preserve relative weights.
    shift=-off
    direct=np.zeros((len(temps),2,2))
    nominal=gap/.07*.1
    width=10.
    for ct,ev,U in sectors(states,energies,gap,coupling):
        pt=np.exp(-(ev[None,:]-shift)/(model.KB_CM*temps[:,None]))
        Zt+=pt.sum(axis=1)
        for start in range(0,len(ev),96):
            sl=slice(start,min(len(ev),start+96))
            x=ev[None,sl]-energies[:,None]
            coord=x/step-low
            left=coord.astype(int);fraction=coord-left
            squared=U[:,sl]**2
            pLE+=np.sum(squared[~ct,:],axis=0)@pt[:,sl].T
            for chan,mask in enumerate((~ct,ct)):
                ids=left[mask].ravel();f=fraction[mask].ravel()
                strength=squared[mask]*HTR[chan]**2
                L=width/(pi*((x[mask]-nominal)**2+width**2))
                for j in range(len(temps)):
                    for dr,W in enumerate((strength*pt[j,sl], strength*ps[j,mask,None])):
                        direct[j,dr,chan]+=np.sum(W*L)
                        w=W.ravel();h=hist[j,dr,chan]
                        # Positive two-node assignment preserves line area and energy centroid.
                        h+=np.bincount(ids,w*(1-f),minlength=nb)
                        h+=np.bincount(ids+1,w*f,minlength=nb)
    hist[:,0]/=Zt[:,None,None];hist[:,1]/=Zs[:,None,None]
    direct[:,0]/=Zt[:,None];direct[:,1]/=Zs[:,None]
    pLE/=Zt
    norms=hist.sum(axis=-1)
    if not np.allclose(norms[:,0,:],np.c_[pLE,1-pLE]*HTR**2,rtol=1e-8,atol=2e-12):
        raise ArithmeticError('triplet-side closure')
    if not np.allclose(norms[:,1,:],HTR**2,rtol=1e-9):raise ArithmeticError('singlet-side closure')
    ft=shift-model.KB_CM*temps*np.log(Zt);fs=-model.KB_CM*temps*np.log(Zs)
    return dict(x=(low+np.arange(nb))*step,hist=hist,pLE=pLE,ft=ft,fs=fs,direct=direct,
                dimension=len(states),nominal_cm=nominal)


def line_shapes(data,step):
    # Include the two published gap settings exactly, in addition to the fixed regular scan.
    gap=np.unique(np.r_[np.arange(-1200.,2200.1,5.),model.CM_PER_EV*np.array([.05,.1]),data['nominal_cm']])
    axis=data['x'];hist=data['hist']
    idx=np.searchsorted(gap,data['nominal_cm'])
    rates=np.zeros((len(TEMPERATURES),len(WIDTHS),2,2,len(gap)))
    n=len(axis)
    for k,width in enumerate(WIDTHS):
        kernel=width/(pi*((np.arange(-(n-1),n)*step)**2+width**2))
        for ti in range(len(TEMPERATURES)):
            for dr in range(2):
                for chan in range(2):
                    conv=fftconvolve(hist[ti,dr,chan],kernel,mode='full')[n-1:2*n-1]
                    rates[ti,k,dr,chan]=np.interp(gap,axis,conv)*RATE_FACTOR
    error=np.max(abs(rates[:,WIDTHS.index(10.),:,:,idx]/(data['direct']*RATE_FACTOR)-1))
    bound=step**2/(4*10**2)*np.exp(step/10)
    if error>(1+bound)**2-1+5e-9:raise ArithmeticError(('histogram translation error',error,bound))
    return gap,rates,error


def run(cut,soft,gap_ev,scale,step):
    h=sha256(Path(__file__).read_bytes()+Path(model.__file__).read_bytes()).hexdigest()[:16]
    dest=RUN/'thermal-transfer'/h;dest.mkdir(parents=True,exist_ok=True)
    label=f'{cut}_{soft or "all"}_{gap_ev}_{scale}_{step}'
    npz=dest/(label+'.npz');meta=dest/(label+'.json')
    lock=(dest/(label+'.lock')).open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if npz.exists() and meta.exists():return json.loads(meta.read_bytes())
    started=time.monotonic()
    gap=gap_ev*model.CM_PER_EV
    coupling=(np.array([73.73,100.90,86.95]) if scale==1.1 else model.COUPLING*scale)
    data=spectral_bins(cut,soft,gap,coupling,step)
    gaps,rates,err=line_shapes(data,step)
    tmp=npz.with_suffix('.part')
    with tmp.open('wb') as f:np.savez_compressed(f,gaps_cm=gaps,rates_per_s=rates,temperatures_K=TEMPERATURES,widths_cm=WIDTHS)
    tmp.replace(npz)
    record=dict(cut_cm=cut,soft=soft,gap_triplet_eV=gap_ev,NAC_scale=scale,line_grid_cm=step,
                states_per_parity=data['dimension'],time_seconds=time.monotonic()-started,
                lower_surface=potential(gap,coupling),triplet_LE_fractions=data['pLE'].tolist(),
                free_triplet_cm=data['ft'].tolist(),free_singlet_at_zero_electronic_energy_cm=data['fs'].tolist(),
                direct_nominal_rate_components_per_s=(data['direct']*RATE_FACTOR).tolist(),
                max_relative_error_nominal_10cm=err,area_strength_cm2=data['hist'].sum(axis=-1).tolist(),
                directions=['T-to-S','S-to-T'],channels=['SOC','HFI'])
    temp=meta.with_suffix('.part');temp.write_text(json.dumps(record,indent=2,allow_nan=False));temp.replace(meta)
    return record


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cut',type=int);p.add_argument('--soft',type=int);p.add_argument('--gap-ev',type=float,default=.07)
    p.add_argument('--scale',type=float,default=1.);p.add_argument('--step',type=float,default=.1)
    args=p.parse_args()
    row=run(args.cut,args.soft,args.gap_ev,args.scale,args.step)
    print(row['cut_cm'],row['soft'],row['NAC_scale'],row['states_per_parity'],round(row['time_seconds'],1),
          row['direct_nominal_rate_components_per_s'][2][0],flush=True)
