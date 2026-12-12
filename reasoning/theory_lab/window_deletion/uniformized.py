"""Independent interval-rate check by Poisson expansion with explicit tail margins."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import ctypes
import json
import subprocess
import tempfile
from pathlib import Path
import numpy as np
from theory_lab.window_deletion.channel_audit import RUN, SOURCE
from theory_lab.window_deletion.rate_intervals import CENTRES, EDGES, PERIOD, SIGMA, measured_kernel, names, network, rows
from theory_lab.window_deletion.window_bounds import box_rates


def ranges(mu):
    radius=np.ceil(10*np.sqrt(mu+1)+65).astype(int)
    return np.maximum(0,np.floor(mu).astype(int)-radius), np.ceil(mu).astype(int)+radius


def poisson_enclose(steps, mu, maximize):
    a,b=ranges(np.array(mu))
    a,b=int(a),int(b)
    mode=int(np.floor(mu))
    if mu==0:
        return steps[0]
    # Relative Poisson weights centred at the mode never overflow.
    wl=np.cumprod(np.arange(mode,a,-1,dtype=float)/mu)[::-1]
    wr=np.cumprod(mu/np.arange(mode+1,b+1,dtype=float))
    w=np.r_[wl,1.,wr]
    value=(w/w.sum()) @ steps[a:b+1]
    # Bernstein/Chernoff tails with r=10 sqrt(mu+1)+65 are < 1e-16.
    # The stochastic one-step operator is nonexpansive. Use a conservative
    # floating-point allowance per step for rate conversion and 3-state sums.
    margin=1.e-16+64*np.finfo(float).eps*(b+len(w)+3)
    return np.clip(value+(margin if maximize else -margin),0.,1.)


def phase(library,initial,horizon,jlo,jhi,rad,nr,lam,maximize,gate):
    mus=np.asarray(horizon)*lam
    n=int(ranges(np.max(mus))[1])
    series=np.empty((n+1,3),dtype=np.float64)
    series[0]=initial
    pointer=ctypes.POINTER(ctypes.c_double)
    inputs=[np.ascontiguousarray(a) for a in (jlo.T,jhi.T,rad,nr)]
    library.interval_steps(series.ctypes.data_as(pointer),ctypes.c_size_t(n),
                           *(a.ctypes.data_as(pointer) for a in inputs),ctypes.c_double(lam),
                           ctypes.c_int(maximize),ctypes.c_int(gate))
    return np.array([poisson_enclose(series,float(mu),maximize) for mu in mus.ravel()]).reshape((*mus.shape,3))


def evaluate(library,row,errors,kernel):
    taus=np.array(row[2:])
    jlo,c,nrlo=network(row,taus+errors)
    jhi,_,nrhi=network(row,taus-errors)
    # Extra slack keeps every diagonal uniformly nonnegative despite rounding.
    lam=float(np.ceil(1.01*max(jhi.sum(axis=0)+c+nrhi)))
    beta=min(c+nrlo)
    delays,mass=kernel
    left=EDGES[:-1,None]-delays
    terms=1
    def remaining(n):
        return np.exp(-beta*(left.min()+n*PERIOD))/(-np.expm1(-beta*PERIOD))
    while remaining(terms)>1.e-14:
        terms+=1
    horizon=left[:,:,None]+PERIOD*np.arange(terms)
    bounds=[]
    for maximum in (False,True):
        nr=nrlo if maximum else nrhi
        end=phase(library,np.zeros(3),5.,jlo,jhi,c,nr,lam,maximum,True)
        preceding=phase(library,end,horizon,jlo,jhi,c,nr,lam,maximum,False)
        bins=preceding[...,0].sum(axis=-1)@mass
        if maximum: bins+=remaining(terms)
        bounds.append(bins)
    k=box_rates(*bounds,EDGES)
    return dict(lambda_per_us=lam,preceding_terms_including_current=terms,
                where_positive_lower=bool(min(bounds[0])>0),bin_mass=[v.tolist() for v in bounds],
                rates_per_us=k.tolist() if k is not None else None,
                lifetime_us=[1/k[1],1/k[0]] if k is not None and k[0]>0 else None)


def run():
    kernel=measured_kernel()
    data=[]
    with tempfile.TemporaryDirectory(dir=RUN) as build:
        lib=Path(build)/"steps.so"
        subprocess.run(["cc","-O2","-fPIC","-shared",str(SOURCE/"interval_steps.c"),"-o",str(lib)],check=True)
        dll=ctypes.CDLL(str(lib))
        dll.interval_steps.restype=None
        for name,row,errors in zip(names,rows,SIGMA):
            outcome=evaluate(dll,row,errors,kernel)
            print(name,outcome["lifetime_us"],flush=True)
            data.append(dict(sample=name,**outcome))
    (RUN/"uniformized.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    run()
