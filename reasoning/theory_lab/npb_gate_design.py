"""Three-gate shape contrast for a finite, Poisson-limited measurement of rare slow regions."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json
import numpy as np
from numpy.polynomial.legendre import leggauss
from theory_lab.npb_tail_window import A,P
from theory_lab.npb_thermal_mixtures import axis
from theory_lab.npb_walks import OUT


def grid_data(T,times,gate,points=20):
    r=json.loads((OUT/'tail-window.json').read_bytes())
    pair=json.loads((OUT/'npb-film-pairs.json').read_bytes())
    def bare(q):
        return next(x['marker'] for x in pair if x['nominal_nm']==13 and x['film']=='bare' and x['panel']==q)
    v=np.array([30.,bare('sigma'),50.])
    tau0=bare('tau')*1e-6*np.exp(axis(T)*v[1]**2)
    tau=r['local_common_prefactor_ns']*1e-6*np.exp(axis(T)*v**2)
    x,w=leggauss(points)
    t=times[:,None]*(1+gate*(1+x)/2)
    Q=gate*times[:,None]/2*w[None,:]
    shape=t[:,:,None]**-A*(1+t[:,:,None]/tau)**-P@np.array(r['early_weights'])
    return t,Q,np.stack([t**-A*(1+t/tau0)**-P,shape])


def select(T,kmax,background,gate=.1):
    times=np.array([.1,.2,.5,1,2,3,5,8,10,15,20,30,40,50,75,105,150,200,250,300])
    t,Q,shape=grid_data(T,times,gate)
    # Exact gate integrals on a k-grid, plus a uniform derivative bound between samples.
    k=np.linspace(0,kmax,21)
    counts=np.einsum('gq,mgq,kgq->mkg',Q,shape,np.exp(-k[:,None,None]*t))
    ref=np.where(times==1.)[0][0]
    signal=counts/counts[:,:,ref,None]
    # Known mean background; independent background calibration uncertainty is excluded.
    variance=(signal+background*times)/signal**2
    worst=np.max(variance,axis=(0,1))
    best=None
    for ids in itertools.combinations(range(len(times)),3):
        a,m,b=times[list(ids)]
        if a*(1+gate)>=m or m*(1+gate)>=b:continue
        frac=(b-m)/(b-a)
        c=np.array([-frac,1.,-(1-frac)])
        contrast=np.log(counts[:,:,list(ids)])@c
        # Both candidate shapes may choose different constant quenching rates within [0,kmax].
        narrow=max(contrast[0].min()-contrast[1].max(),
                   contrast[1].min()-contrast[0].max())-gate*m*(k[1]-k[0])
        if narrow<=0:continue
        dev=np.abs(c)*np.sqrt(worst[list(ids)])
        budget=(3*dev.sum()/narrow)**2
        if best is None or budget<best['reference_photons']:
            best=dict(gates_ms=[a,m,b],weights=c.tolist(),minimum_log_separation=narrow,
                      pulse_fractions=(dev/dev.sum()).tolist(),reference_photons=budget,
                      predicted_signal_per_reference=signal[:,0,list(ids)].tolist())
    return best


def verify(T,kmax,background,design):
    # Simulate complete photon counts (including shot noise of the known background).
    grid=np.array(design['gates_ms'])
    ts=np.r_[grid,1.]
    t,q,shape=grid_data(T,ts,.1,points=36)
    rates=np.linspace(0,kmax,61)
    counts=np.einsum('gq,mgq,kgq->mkg',q,shape,np.exp(-rates[:,None,None]*t))
    rel=counts[:,:,:3]/counts[:,:,3,None]
    c=np.array(design["weights"])
    pop=np.log(rel)@c
    high0=pop[0].mean()>pop[1].mean()
    cut=(pop[0].min()+pop[1].max())/2 if high0 else (pop[0].max()+pop[1].min())/2
    shots=design['reference_photons']*np.array(design['pulse_fractions'])
    rng=np.random.default_rng(12708)
    records=[]
    for model in [0,1]:
        i=np.argmin(abs(pop[model]-cut))
        signal=shots*rel[model,i];bg=shots*background*grid
        y=rng.poisson(signal+bg,size=(30000,3))-bg
        ok=np.min(y,axis=1)>0
        stat=np.log(y[ok]/shots)@c
        correct=(stat>cut) if (high0==(model==0)) else (stat<cut)
        records.append(dict(model=model,kappa=rates[i],min_expected_signal=signal.min(),
                            valid_fraction=ok.mean(),correct_fraction=correct.sum()/len(y),
                            trials=len(y)))
    return records


if __name__=='__main__':
    result=[]
    for temp in [90,110,155]:
        for rate in [0.,1/243,1/75]:
            for noise in [0.,.001]:
                obs=select(temp,rate,noise)
                result.append(dict(T=temp,max_rate_per_ms=rate,background_rate_fraction=noise,design=obs,
                                   independent_trials=verify(temp,rate,noise,obs) if obs else None))
    (OUT/'gate-design.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
