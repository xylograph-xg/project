"""Sharp finite-quench bound from energy support, reversible midpoint conditioning."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import mpmath as mp
import numpy as np
from scipy.linalg import expm
from scipy.optimize import differential_evolution
from theory_lab.exciton_basin_network import KB, OUT


def edge(x):
    with mp.workdps(55):
        x=mp.mpf(str(x))
        s=mp.expm1(x)/x
        gap=mp.log(s)-1+1/s
        d=mp.findroot(lambda t:t+2*mp.sinh(t/2)-gap,(mp.mpf(0),gap))
        high_mgf=s
        low_mgf=s*mp.exp(-d)
        probability_broad=1/(1+mp.exp(d/2))
        endpoint_high=(s-1)/mp.expm1(x)
        middle=mp.log(low_mgf)/x
        optimum=(gap-d)*mp.tanh(d/4)/x
        return tuple(map(float,(optimum,probability_broad,endpoint_high,middle)))


def independent_opt(x):
    # Optimize the physical DOS directly: broad-basin population, high endpoint
    # fraction within it, and energy of the other (single-state) basin.
    def excess(v):
        w,h,mid=v
        m1=1+h*np.expm1(x)
        m2=np.exp(x*mid)
        return w*(1-w)*(h-mid)*(m1-m2)/(w*m1+(1-w)*m2)
    res=differential_evolution(excess,[(0,1)]*3,seed=99031,tol=1e-10,
                               atol=1e-19,polish=True,popsize=12)
    return -float(res.fun)


def witness(x):
    limit,w,h,mid=edge(x)
    pi=np.array([w*(1-h),1-w,w*h])
    e=np.array([0.,mid,1.]); z=np.exp(x*e);q=pi*z/(pi@z)
    p=np.array([q[[0,2]].sum()*(1-h),q[1],q[[0,2]].sum()*h])
    delta=float((p-pi)@e)
    exact=-w*(1-w)*(h-mid)*(1+h*np.expm1(x)-np.exp(x*mid))/(pi@z)
    assert abs(delta+limit)<5e-15 and abs(exact-limit)<4e-15
    return dict(x=x,deficit_per_bandwidth=limit, cubic=x**3/1024,
                broad_basin_mass=w,high_endpoint_within_broad=h,middle_fraction_of_span=mid)


def random_midpoints():
    rng=np.random.default_rng(871688)
    errors=[]; margins=[]
    for _ in range(1200):
        n=int(rng.integers(3,15));e=np.sort(rng.uniform(size=n))
        e=(e-e[0])/(e[-1]-e[0]);pi=rng.dirichlet(np.full(n,1.5))
        x=float(rng.uniform(.003,8.));z=np.exp(x*e);q=pi*z/(pi@z)
        c=rng.lognormal(-4,2,(n,n));c=(c+c.T)/2
        l=(c-np.diag(c.sum(axis=0)))/pi
        half=expm(rng.uniform(.005,1.)*l)
        # For each intermediate state, both endpoints have the same conditional law.
        m=half.T@e; mgf=half.T@z
        actual=(half@half@q-pi)@e
        projected=pi@(m*mgf)/(pi@z)-pi@m
        margins.append(actual+edge(x)[0]); errors.append(abs(projected-actual))
    assert min(margins)>-2e-10 and max(errors)<3e-10
    return dict(networks=len(errors),midpoint_abs_error=max(errors),smallest_margin=min(margins))


if __name__=='__main__':
    xs=(.01,.1,.3,.6,1.,2.,4.,8.)
    verify={str(x):independent_opt(x) for x in (.3,1.,2.,4.,8.)}
    for x in verify:
        assert abs(verify[x]-edge(float(x))[0]) < 1e-9
    examples=[]
    for hot in (305.,310.,330.,360.):
        eps=(1/300.-1/hot)/KB
        for span in (80.,160.,240.):
            examples.append(dict(bath_K=300.,source_K=hot,span_meV=span,
                                 deficit_meV=span*edge(eps*span)[0]))
    out=dict(universal=[witness(x) for x in xs],independently_optimized=verify,
             midpoint=random_midpoints(),examples=examples)
    (OUT/'bandwidth.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
