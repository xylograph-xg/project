"""Checks with calibrated nonthermal births, unobserved tails and broken reversibility."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.linalg import expm
from scipy.optimize import differential_evolution
from scipy.spatial import ConvexHull

from theory_lab.exciton_basin_network import OUT
from theory_lab.exciton_bandwidth_bound import edge


def endpoints(mass, index, theta):
    return mass[index]*(1-theta)+mass[(index+1)%len(mass)]*theta


def calibrated(signal,birth):
    # The conditional means (reported signal and birth/thermal ratio) form a polygon.
    points=np.column_stack((signal,birth))
    polygon=points[ConvexHull(points).vertices]
    candidate=(0.,None)
    for i in range(len(polygon)):
        for j in range(len(polygon)):
            def objective(t):
                m,l=endpoints(polygon,i,t[0])
                n,h=endpoints(polygon,j,t[1])
                if h<l or n>m:return 0.
                return -(m-n)*(np.sqrt(h)-np.sqrt(l))/(np.sqrt(h)+np.sqrt(l))
            res=differential_evolution(objective,[(0,1),(0,1)],seed=1947+i*50+j,
                                       tol=1e-9,popsize=8,polish=True)
            if -res.fun>candidate[0]:
                x=endpoints(polygon,i,res.x[0]);y=endpoints(polygon,j,res.x[1])
                candidate=(-res.fun,[x.tolist(),y.tolist()])
    return dict(method="heuristic differential evolution", certified=False, value=candidate[0],conditional_pairs=candidate[1],vertices=polygon.tolist())


def tail():
    eta=.005
    out=[]
    for m in (5.,15.,30.,100.,500.):
        a=2*eta
        pi=np.array([eta,1-eta-a*np.exp(-m),a*np.exp(-m)])
        mass=np.array([eta*np.exp(-m),pi[1],a])
        q=mass/mass.sum()
        e=np.array([-m,0.,m]);p=q.copy();b=np.array([0,2])
        p[b]=q[b].sum()*pi[b]/pi[b].sum()
        out.append(dict(depth=m,thermal_hidden=float(pi[b].sum()),hot_hidden=float(q[b].sum()),
                        plateau_deficit=-float((p-pi)@e)))
    assert out[-1]['plateau_deficit']>2.
    return out


def driven_ring():
    n=12;t=5.8
    # Static canonical energies, a clockwise circulation with its own stationary dissipation.
    e=.5*(1+np.cos(2*np.pi*np.arange(n)/n)); pi=np.exp(-.2*e);pi/=pi.sum()
    eps=.08;q=pi*np.exp(eps*e);q/=q.sum()
    flux=np.zeros((n,n))
    for i in range(n):
        flux[(i+1)%n,i]=1.35/n;flux[(i-1)%n,i]=.08/n
    rates=flux/pi
    l=rates-np.diag(rates.sum(axis=0))
    cref=(flux+flux.T)/2/pi
    ls=cref-np.diag(cref.sum(axis=0))
    assert np.max(abs(l@pi))<2e-15 and np.max(abs(ls@pi))<2e-15
    p=expm(l*t)@q;ps=expm(ls*t)@q
    obs=-float((p-pi)@e);base=-float((ps-pi)@e)
    bound=edge(eps)[0]
    mask=flux>0
    entropy=float(np.sum(flux[mask]*np.log(flux[mask]/flux.T[mask])))
    r=max(q/pi)
    lower=8*max(0.,obs-bound)**2/(r*t)
    assert lower>0 and entropy>=lower and base<=bound
    # Time integral of the row-wise relative entropy rate. Use the block exponential.
    path_rate=(rates*np.log(np.divide(rates,cref,out=np.ones_like(rates),where=cref>0))).sum(axis=0)
    block=np.zeros((n+1,n+1));block[:n,:n]=l;block[n,:n]=path_rate
    path=float((expm(block*t)@np.r_[q,0.])[-1])
    margins = [path - 2*(obs-base)**2, r*t*entropy/4 - path]
    if not all(margin > 1e-11 for margin in margins):
        raise ArithmeticError("path entropy inequality unresolved at floating-point accuracy")
    return dict(ring_states=n,age=t,tilt=eps,measured_deficit=obs,
                reversible_reference_deficit=base,reversible_bound=bound,
                numerical_path_margins=margins, entropy_rate=entropy,entropy_rate_lower=lower,path_KL=path)


if __name__=='__main__':
    e=np.array([0.,.2,.55,.75,1.])
    w=np.array([.5,.52,.65,1.2,2.])
    f=calibrated(e,w)
    data=dict(calibration=dict(observable=e.tolist(),relative_birth=w.tolist(),envelope=f),
              missed_tails=tail(),cycle=driven_ring())
    (OUT/'calibration.json').write_text(json.dumps(data,indent=2,allow_nan=False)+'\n')
