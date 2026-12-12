"""Which pulse-distribution mismatches can imitate changing encounter yield?"""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import numpy as np
from scipy.optimize import brentq, minimize_scalar
from scipy.special import exprel

from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_step_flux import write_receipt


def span(s,z):
    return ((1+np.sqrt(s*z))/(np.sqrt(s)+np.sqrt(z)))**4


def ratio_needed(goal,z):
    g=goal**.25
    return ((g*np.sqrt(z)-1)/(np.sqrt(z)-g))**2 if g<np.sqrt(z) else None


def u(t,k):
    return t*exprel(-k*t)


def measurements(t,n,k,gamma,df):
    # N(t) = n*exp(-k*t)/(1+gamma*n*u(t)).
    # Integral N dt is a log ratio. Particle balance supplies integral gamma*N^2 dt.
    a,b=t,1.1*t
    ua,ub=u(a,k),u(b,k)
    den=1+gamma*n*ua
    mean=np.log1p(gamma*n*(ub-ua)/den)/(gamma*(b-a))
    if not df:
        return mean
    na=n*np.exp(-k*a)/den
    nb=n*np.exp(-k*b)/(1+gamma*n*ub)
    return (na-nb)/(b-a)-k*mean


def fit_curves(series,k,collision_floor=0.):
    def scales(gamma,ratio):
        bounds=[]
        for j,v in enumerate(series):
            t,y=v.T
            low=max(y/measurements(t,ratio,k,gamma,j))
            high=min(y/measurements(t,1.,k,gamma,j))
            bounds.append((low,high))
        return bounds

    def needed(loggamma):
        g=np.exp(loggamma)
        def cost(s):
            return max(a/b-1 for a,b in scales(g,s))
        if cost(100)>0:
            return 100.
        return brentq(cost,1.,100.,xtol=1e-11)
    last=1.1*max(v[-1,0] for v in series)
    low_gamma=collision_floor*k/(np.exp(-k*last)-collision_floor*k*u(last,k))
    probe=np.linspace(np.log(max(np.exp(-7.),low_gamma)),3.,81)
    scores=np.array([needed(x) for x in probe])
    j=scores.argmin()
    best=minimize_scalar(needed,bounds=(probe[max(0,j-1)],probe[min(len(probe)-1,j+1)]),
                         method='bounded',options={'xatol':1e-10})
    gamma=np.exp(best.x)
    ratio=best.fun*(1+1e-7)
    fits=[]
    for j,(v,(low,high)) in enumerate(zip(series,scales(gamma,ratio))):
        gain=np.sqrt(low*high)
        drives=[brentq(lambda n:gain*measurements(t,n,k,gamma,j)-y,1-1e-8,ratio+1e-8)
                for t,y in v]
        t,y=v.T
        pred=gain*measurements(t,np.array(drives),k,gamma,j)
        assert max(abs(pred/y-1))<1e-8
        fits.append(dict(channel='DF' if j else 'PH',times_ms=t.tolist(),observed=y.tolist(),
                         inferred_relative_initial_densities=drives,gain=gain,
                         max_relative_error=max(abs(pred/y-1))))
    return dict(k_per_ms=k,gamma_times_min_initial_density_per_ms=gamma,
                minimum_collision_over_linear_rate=gamma*np.exp(-k*last)/((1+gamma*u(last,k))*k),
                feasible_max_over_min_initial_density=ratio,
                max_symmetric_deviation_from_midrange=(ratio-1)/(ratio+1),channels=fits)


def check_span():
    rng=np.random.default_rng(813)
    worst=0.
    for _ in range(1500):
        s=rng.uniform(1,30)
        z=rng.uniform(1,3)
        a=10**rng.uniform(-3,2)
        n=rng.uniform(1,s,10)
        weights=rng.dirichlet(np.ones(10),2)
        early=weights@(n/(1+a*n))**2
        late=weights@(n/(1+a*z*n))**2
        contrast=(early[0]/early[1])/(late[0]/late[1])
        worst=max(worst,max(contrast,1/contrast)/span(s,z))
        b=1/np.sqrt(s*z)
        endpoint=((1+b)*(1+s*z*b)/((1+s*b)*(1+z*b)))**2
        assert abs(endpoint-span(s,z))<1e-12
    assert worst<=1+1e-12
    return worst


def run():
    ph,df=load_series(85)
    early=[x[(x[:,0]>=1)&(x[:,0]<=2)] for x in (ph,df)]
    first,last=1.1848244094555382,1.6804043142252596
    ratios={'1_to_2':2.,'three_gates_opening':1.1*last/first,
            'three_gates_centered':1.05*last/(.95*first)}
    cases=[dict(label=label,z_max=z,n_max_over_n_min=s,conversion_span_upper=span(s,z))
           for label,z in ratios.items() for s in (1.25/.75,1.4/.6,4.,10.)]
    return dict(fixed_ensemble_bounds=cases,
                density_range_for_span_1p61={label:ratio_needed(1.61,z) for label,z in ratios.items()},
                independent_random_mixture_checks=1500,max_ratio_to_upper=check_span(),
                time_varying_pulse_distribution_witness=fit_curves(early,1/243),
                collision_dominated_witness=fit_curves(early,1/243,10.))


if __name__=='__main__':
    write_receipt(OUT/'pump-ensemble.json',run())
