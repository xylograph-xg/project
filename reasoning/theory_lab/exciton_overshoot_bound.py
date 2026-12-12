"""Kinetic-independent bounds on cooling below the bath, and a sharp limiting family."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from scipy.linalg import expm
from scipy.special import logsumexp

from theory_lab.exciton_basin_network import OUT
from theory_lab.exciton_equilibrium_order import eq, ma


def bounds(pi, q, energy, memory):
    u=energy-pi@energy
    v=q/pi-1
    variance=pi@(u*u)
    covariance=pi@(u*v)
    product=variance*(pi@(v*v))
    residual=v-covariance/variance*u
    orthogonal=variance*(pi@(residual*residual))
    # Rationalized form avoids subtracting two almost equal positive quantities.
    floor=-orthogonal/(2*(np.sqrt(product)+covariance))
    conditioned=memory*covariance-np.sqrt(max(0.,memory*(1-memory))*orthogonal)
    return float(floor),float(conditioned),float(orthogonal/product)


def random_checks():
    rng=np.random.default_rng(5589313)
    slack=[]
    for sample in range(800):
        n=rng.integers(3,14)
        e=np.sort(rng.uniform(-2,2,n))
        beta=rng.uniform(.2,1.3)
        pi=eq(e,beta); q=eq(e,beta-rng.uniform(.001,beta))
        matrix=rng.lognormal(0,2,(n,n))
        matrix=(matrix+matrix.T)/2; np.fill_diagonal(matrix,0)
        l=ma(e,beta,matrix)
        k=rng.uniform(.05,5.)
        if sample%2:
            t=expm(l/k)
        else:
            t=np.linalg.solve(k*np.eye(n)-l,k*np.eye(n))
        u=e-pi@e
        memory=float(u@t@(pi*u)/(pi@(u*u)))
        lower,conditional,cutoff=bounds(pi,q,e,memory)
        actual=(t@q-pi)@e
        assert -.0000001 <= memory <= 1.0000001
        assert actual >= conditional-2e-11 and conditional>=lower-2e-11
        slack.append(actual-conditional)
    return dict(networks=len(slack),minimum_margin=min(slack))


def sharp(x):
    # Nine equiprobable microstates at beta=0 with degeneracies 1:4:4 at -1,0,+1.
    e=np.repeat([-1.,0.,1.],[1,4,4])
    b=(e!=0); beta=np.log(2)+x/4
    pi=eq(e,beta); q=eq(e,beta-x)
    p=q.copy(); projector=np.zeros((len(e),len(e)))
    for group in (b,~b):
        cond=pi[group]/pi[group].sum()
        p[group]=q[group].sum()*cond
        projector[np.ix_(group,group)]=cond[:,None]
    # Repeated canonical resampling within basin at rate 1 and globally at h>0.
    # Its stationary age kernel follows from the three orthogonal eigenspaces.
    h=x**8
    k=x**4
    global_proj=np.broadcast_to(pi[:,None],(len(e),len(e)))
    filt=global_proj+k/(k+h)*(projector-global_proj)+k/(k+h+1)*(np.eye(len(e))-projector)
    u=e-pi@e
    actual=float((filt@q-pi)@e)
    memory=float(u@filt@(pi*u)/(pi@(u*u)))
    lower,conditioned,cutoff=bounds(pi,q,e,memory)
    return dict(x=x,plateau=float((p-pi)@e),steady=actual,floor=lower, cubic=-x**3/64,
                fraction_of_bound=actual/lower, memory=memory, cutoff=cutoff,
                conditioned_floor=conditioned)


def switched(x):
    e=np.array([0.,1.,2.]); pi=eq(e,1.); q=eq(e,1.-x)
    def interval(i,j):
        bonds=np.full((3,3),1e-5); np.fill_diagonal(bonds,0.)
        bonds[i,j]=bonds[j,i]=2.
        l=ma(e,1.,bonds)
        assert np.max(np.abs(l@pi))<1e-15
        return expm(5*l)
    t1=interval(0,1);t2=interval(0,2)
    actual=float((t2@t1@q-pi)@e)
    floor=bounds(pi,q,e,.5)[0]
    return dict(x=x,delta=actual,delta_per_x=actual/x,constant_generator_bound=floor)


def gaussian(sigma,x):
    # x = sigma * (beta - beta_s)
    width=np.sqrt(np.expm1(x*x))
    return dict(x=x, max_deficit_meV=sigma*(width-x)/2,
                cutoff=1-x*x/np.expm1(x*x))


if __name__=='__main__':
    out=dict(random=random_checks(),sharp=[sharp(float(x)) for x in np.geomspace(.2,.002,18)],
             switched=[switched(x) for x in (.1,.03,.01,.003,.001)],
             gaussian_40meV=[gaussian(40,x) for x in (.05,.1,.2,.4,.8,1.2)])
    assert .997 < out['sharp'][-1]['fraction_of_bound'] < 1.001
    assert all(r['delta']<r['constant_generator_bound'] for r in out['switched'])
    (OUT/'overshoot.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
