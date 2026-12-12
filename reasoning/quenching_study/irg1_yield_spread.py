"""Tradeoff of across-film quantum efficiency and independently bounded interface scatter."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.optimize import minimize_scalar

from .irg1_quantum_yield import LENGTH,YIELD,ERROR,cap_and_length
from .same_film import RUN


def profile(D,k,thin,R,alpha):
    ell=np.sqrt(D/k)
    a,b=np.array(thin).T
    window=(max(a)/R,min(b))
    if window[0]>window[1]:return None
    h=ell*np.tanh(LENGTH/ell)*k
    if alpha is None:
        near=np.ones(len(LENGTH))
        far=1/np.cosh(LENGTH/ell)
    else:
        near=far=np.array([cap_and_length(L,ell,alpha)[0] for L in LENGTH])
    def phi(s):
        maxloss=near*(R*s)/(h+R*s)
        minloss=far*s/(h+s)
        return (YIELD-ERROR)/(1-minloss),np.minimum(1,(YIELD+ERROR)/(1-maxloss))
    def scatter(s):
        lo,hi=phi(s)
        if np.any(lo>hi):return 1e6+max(lo-hi)
        return max(1.,max(lo)/min(hi))
    grid=np.linspace(*window,65)
    vals=np.array([scatter(s) for s in grid])
    ix=vals.argmin()
    best=(vals[ix],grid[ix])
    for i in np.flatnonzero((vals[1:-1]<vals[:-2])&(vals[1:-1]<=vals[2:]))+1:
        sol=minimize_scalar(scatter,bounds=grid[[i-1,i+1]],method='bounded')
        best=min(best,(sol.fun,sol.x))
    if best[0]>=1e6:return None
    lower,upper=phi(best[1])
    choose=np.clip(min(upper),lower,upper)
    np.testing.assert_allclose(max(choose)/min(choose),best[0],atol=1e-9)
    return dict(Gamma=best[0],S_window=[best[1],R*best[1]],phi_witness=choose.tolist())


def main():
    td=json.loads((RUN/'irg1-compatibility.json').read_bytes())
    out=[]
    for row in td['fits']:
        if row['D'] is None or row['reference']=='same' or not row['free_amplitudes']:
            continue
        D=row['D']
        thin=row['independent']['boxes'][-1]['speed_intervals']
        for k in (1.,1.15,1.3):
            for R in (1.,1.1,1.5,2.,4.,5.,8.,16.,64.):
                for alpha in (None,0.,.01,-.01,.03,-.03):
                    out.append(dict(D=D,k=k,reference=row['reference'],R=R,alpha=alpha,
                                    fit=profile(D,k,thin,R,alpha)))
    (RUN/'irg1-yield-spread.json').write_text(json.dumps(dict(rows=out,
               assumptions="Any-G means arbitrary positive generation shape for each thick film, allowing concentration at either wall in the closure. Log .15 thin error; free amplitudes; same thick reference speed in each pair."),separators=(',',':'),allow_nan=False)+'\n')
    print([(z['R'],z['alpha'],z['fit']['Gamma']) for z in out if z['reference']==4 and
           z['D']==td['fits'][8]['D'] and z['k']==1.15 and z['alpha'] in (None,0.)])

if __name__=='__main__':
    main()
