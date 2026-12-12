"""Measure visible rate dispersion for two different projections of the same lattice."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.linalg import eigh

from theory_lab.exciton_basin_network import KB, OUT, landscape


def contrast(pi,mask):
    p=pi@mask
    return np.sqrt(pi)*(mask-p)/np.sqrt(p*(1-p))


def run():
    rng_samples=128
    all_rows={}
    for seed in range(rng_samples):
        phase,e,i,j=landscape(2,8,seed)
        beta=1/(KB*270)
        pi=np.exp(-beta*(e-e.min()));pi/=pi.sum()
        for eta in (1e-4,.01,1.):
            cond=np.minimum(pi[i],pi[j])*np.where(phase[i]==phase[j],1.,eta)/4
            graph=np.zeros((len(e),len(e)))
            np.add.at(graph,(i,j),-cond);np.add.at(graph,(j,i),-cond)
            graph-=np.diag(graph.sum(axis=0))
            freq,vec=eigh(graph/np.sqrt(pi[:,None]*pi))
            assert abs(freq[0])<2e-13
            for name,mask in [('phase',phase),('energy',e<=np.median(e))]:
                visible=(contrast(pi,mask)@vec)**2
                assert visible[0]<1e-17
                for lag in (1.,10.,100.,1000.):
                    # The common death factor at each lag cancels in the ratio.
                    k=.01
                    w=-np.expm1(-.3*lag*(freq+k))/(freq+k)
                    mass=visible*w;mass/=mass.sum()
                    x=np.exp(-lag*freq)
                    mean=mass@x; second=mass@(x*x)
                    cv2=mass@((x-mean)**2)/mean**2
                    spread=second/mean**2
                    assert abs(spread-1-cv2)<1e-10
                    signal=second*np.exp(-2*k*lag)
                    key=f'{eta}/{name}/{lag}'
                    all_rows.setdefault(key,[]).append((spread,signal))
    result={key:dict(spread_quantiles=np.quantile(np.array(v)[:,0],[.1,.5,.9]).tolist(),
                     median_gate2_over_gate0=np.median(np.array(v)[:,1])) for key,v in all_rows.items()}
    return dict(seeds=rng_samples,sites=128,T_K=270,total_loss=.01,values=result)


if __name__=='__main__':
    (OUT/'spatial-bands.json').write_text(json.dumps(run(),indent=2,allow_nan=False)+'\n')
