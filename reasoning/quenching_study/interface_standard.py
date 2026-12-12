"""Calibrate relative across-film Robin speeds using four absolute steady intensity states."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

from .same_film import Film,REFERENCE,RUN,direct

GOALS=(1.033129597788684,1.0522197401478959,1.1305232228502955)
SIGNS=np.array([1.,-1.,1.,-1.])


def ratio(x):
    a,b,c,d=x
    return (a-c)*(b-d)/((a-d)*(b-c))


def log_derivative(x):
    a,b,c,d=x
    K=ratio(x)
    g=np.array([1/(a-c)-1/(a-d),1/(b-d)-1/(b-c),1/(b-c)-1/(a-c),1/(a-d)-1/(b-d)])
    return K*g/((K-1)*(2-K))


def t_from_k(K):
    if K>=2:return np.inf
    return max(0.,2*(K-1)/(2-K))


def bounds(x,e):
    if min(-np.diff(x))<=2*e:return 0.,np.inf
    return t_from_k(ratio(x-e*SIGNS)),t_from_k(ratio(x+e*SIGNS))


def scatter(x,e):
    intervals=[bounds(row,e) for row in x]
    # Every possible max/min pair must be in two distinct films.
    return max(max(1.,hi/lo if lo else np.inf) for i,(_,hi) in enumerate(intervals)
               for j,(lo,_) in enumerate(intervals) if i!=j)


def forward(L,D,speeds):
    a,h,_=Film(L,[REFERENCE]).coefficients(D)
    return np.array([1-a[0]*S/(1+h*S) for S in speeds])


def one(p):
    S=5.
    x=np.array([forward(L,20,[0.,S,S+p,S+2*p]) for L in (5.,10.,15.)])
    estimates=[t_from_k(ratio(y)) for y in x]
    np.testing.assert_allclose(estimates,S/p,rtol=1e-12)
    tol=[]
    for target in GOALS:
        err=brentq(lambda e:scatter(x,e)-target,0.,.01,xtol=1e-15)
        for signal in x:
            corners=[t_from_k(ratio(signal+err*np.array(signs))) for signs in itertools.product((-1,1),repeat=4)]
            np.testing.assert_allclose(bounds(signal,err),[min(corners),max(corners)],atol=1e-13)
        var=[np.sum(log_derivative(s)**2*s) for s in x]
        z=norm.isf(.05/(2*3))
        N=z*z*sum(sorted(var)[-2:])/np.log(target)**2
        tol.append(dict(R=target,absolute_per_state_halfwidth=err,N_per_state_equal_exposure=N))
    return dict(p=p,normalized_intensities=x.tolist(),t_estimates=estimates,tolerance=tol)


def main():
    rows=[one(p) for p in (1.25,2.5,5.,10.,20.,40.)]
    stress=[]
    for S,p1,p2,blank in ((5.,5.,5.,1.),(5.,5.,5.25,0.),(5.,5.,4.75,0.),(5.,5.25,5.25,0.)):
        # Independent BVP for the quenched read and the zero-speed reference;
        # a common detector offset and gain applied to all four reads changes no ratio.
        states=[blank,S,S+p1,S+p1+p2]
        x=[1-direct(10.,REFERENCE,20.,s)[2] for s in states]
        apparent=5*t_from_k(ratio(3.7*np.array(x)+.18))
        stress.append(dict(true_speeds=states,assumed_step=5.,apparent_S=apparent))
    # On truly geometry-matched standards a stronger reference gives only a
    # lower bound on saturation. Replacing capacity by that bound is conservative.
    film=Film(10.,[REFERENCE])
    a,h,_=film.coefficients(20.)
    cap=a[0]/h
    dmin=film.loss(20.,5.)[0]
    ref=[]
    for Sref in (10.,20.,100.,np.inf):
        strong=a[0]/(h+(0. if np.isinf(Sref) else 1/Sref))
        ref.append(dict(Sref=None if np.isinf(Sref) else Sref,strong_loss=strong,
            allowed_loss_spread=[R*strong*dmin/(strong+(R-1)*dmin)-dmin for R in GOALS]))
    out=dict(ideal=rows,calibration_stress=stress,same_geometry_capacity=cap,
             same_geometry_dmin=dmin,stronger_reference=ref,
             Poisson="N counts expected in the unquenched channel at the exposure used for EACH state/film. Normal delta limit, 3 pair comparisons Bonferroni 95%; excludes apparatus drift.")
    (RUN/'interface-standard.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n')
    print([(r['p'],r['tolerance'][0]) for r in rows],stress)

if __name__=='__main__':
    main()
