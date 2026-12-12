"""Interval-rate backward probabilities for binned photon counts (microseconds)."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json
import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import differential_evolution
from theory_lab.window_deletion.channel_audit import RUN, generator
from theory_lab.cross_material_kinetics.oqao import extract, names, rows
from theory_lab.cross_material_kinetics.window import bin_signal, modes, lifetime
from theory_lab.window_deletion.window_bounds import box_rates

EDGES=np.arange(10.,101.,5.)
CENTRES=(EDGES[1:]+EDGES[:-1])/2
SIGMA=np.array([[16,3,30,3,30],[7,.1,3,3,5],[40,.1,.8,15,20],[3,.01,.8,2,70]])
PERIOD=1e6/1326


def measured_kernel():
    (t,y), *_=extract()
    select=(t>=-.3)&(t<=2.4)
    d=t[select]-t[y.argmax()]
    m=np.maximum(0,y[select]-y[(t>=10)&(t<100)].mean())
    return d,m/m.sum()


def network(row, times):
    isc,rad=1000/np.array(row[:2])
    r,u,v,le,ll=1/np.asarray(times)
    j=np.array([[0.,r,0.],[isc,0.,v],[0.,u,0.]])
    return j,np.array([rad,0.,0.]),np.array([0.,le,ll])


def backward_box(row,errors,kernel,tol=1e-10):
    times=np.array(row[2:])
    j_lo,c,non_lo=network(row,times+errors)
    j_hi,_,non_hi=network(row,times-errors)
    beta=min(c+non_lo)
    delays,mass=kernel
    left=EDGES[:-1,None]-delays
    assert left.min()>0 and np.allclose(np.diff(EDGES),5.)
    # Bound all omitted preceding pulses, including the worst IRF offset.
    if not np.isfinite(beta) or beta <= 0:
        raise ValueError("preceding pulse tail requires positive decay")
    n=max(1, int(np.ceil((-np.log(1.e-14 * -np.expm1(-beta*PERIOD))/beta - left.min())/PERIOD)))
    times_out=left[:,:,None]+np.arange(n)*PERIOD
    results=[]
    for maximum in (False,True):
        def rhs(reward):
            def update(t,values):
                # difference[dest,source]. To optimise, each rate takes an endpoint.
                diff=values[:,None]-values[None,:]
                j=np.where(diff>=0,j_hi if maximum else j_lo,j_lo if maximum else j_hi)
                nr=non_lo if maximum else non_hi  # values are nonnegative
                return (j*diff).sum(axis=0) + c*(reward-values) - nr*values
            return update
        first=solve_ivp(rhs(1.),(0.,5.),np.zeros(3),method="Radau",rtol=tol,atol=tol*1e-4)
        if not first.success:
            raise ArithmeticError(first.message)
        second=solve_ivp(rhs(0.),(0.,times_out.max()),first.y[:,-1],method="Radau",
                         rtol=tol,atol=tol*1e-4,dense_output=True)
        if not second.success:
            raise ArithmeticError(second.message)
        vals=second.sol(times_out.ravel())[0].reshape(times_out.shape)
        sums=vals.sum(axis=-1)@mass
        if maximum: sums+=np.exp(-beta*(left.min()+n*PERIOD))/(-np.expm1(-beta*PERIOD))
        results.append(sums)
    return np.array(results),n


def exact(row,times,kernel):
    j,c,non=network(row,times)
    p,a=modes(generator(j,c+non),np.eye(3)[0],c)
    delays,mass=kernel
    last=delays.max()
    assert EDGES[0] > last
    transfer=mass @ np.exp((delays-last)[:,None]*p)
    # For a gate after the whole IRF, each exponential is scaled by its own kernel integral.
    factor=a*transfer/(-np.expm1(-PERIOD*p)*p)
    return (np.exp(-(EDGES[:-1]-last)[:,None]*p) * -np.expm1(-np.diff(EDGES)[:,None]*p)) @ factor


def run():
    kernel=measured_kernel()
    result=[]
    for name,row,errors in zip(names,rows,SIGMA):
        times=np.array(row[2:])
        # Endpoint selection multiplies the switching difference, so the RHS
        # is continuous, but the Radau interpolation has no outward error bound.
        coarse,_=backward_box(row,errors,kernel)
        box,n=backward_box(row,errors,kernel,tol=1e-12)
        discrepancy=float(np.max(abs(coarse-box)))
        if not np.isfinite(discrepancy) or discrepancy > 2e-9:
            raise ArithmeticError("rate envelope did not stabilize")
        values=[exact(row,times+errors*sgn,kernel) for sgn in itertools.product([-1,1],repeat=5)]
        values=np.array(values)
        assert np.all(values>=box[0]-2e-9) and np.all(values<=box[1]+2e-9)
        slopes=box_rates(*box,EDGES)
        centre=exact(row,times,kernel)
        # Constant parameters across time preserve inter-bin correlations.
        # Search extrema as a numerical comparison, with no global-optimality claim.
        def tau(z):
            return lifetime(exact(row,times+np.array(z)*errors,kernel),CENTRES)
        found=[]
        for direction in (1.,-1.):
            opt=differential_evolution(lambda z:direction*tau(z),[(-1.,1.)]*5,seed=3152,
                                       maxiter=85,popsize=8,tol=2e-7,polish=True)
            found.append(dict(lifetime_us=tau(opt.x),standardized=opt.x.tolist()))
        corner_tau=[lifetime(y,CENTRES) for y in values]
        result.append(dict(sample=name, certified=False, method="numerical Radau envelope", refinement_delta=discrepancy, margin_units="reported 90% marginal time intervals, simultaneous rectangular sensitivity domain only",
                           fixed_singlet_ns=row[:2],triplet_ns_note="all 5 triplet times in us",
                           nominal_us=lifetime(centre,CENTRES), periodic_terms=n, rate_box_per_us=slopes.tolist(),
                           lifetime_box_us=[1/slopes[1],1/slopes[0]] if slopes[0]>0 else None,
                           box_photons=box.tolist(), constant_corners_us=[min(corner_tau),max(corner_tau)],
                           continuous_search=found))
        print(name,result[-1]["lifetime_box_us"],result[-1]["constant_corners_us"],flush=True)
    (RUN/"rate-intervals.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    run()
