"""Deletion costs for a changed photon band maximum, with and without a common line kernel."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from math import exp, pi, sqrt
import numpy as np
from scipy.optimize import linprog
from scipy.special import ndtr
from theory_lab.npb_walks import OUT


def normal(x):
    return np.exp(-np.asarray(x)**2/2)/sqrt(2*pi)


def clipped(d):
    return 2*ndtr(d) - 1 - 2*d*normal(d)


def photon_clipping():
    cases = []
    for d in (.1,.25,.5,1.,2.):
        x = np.linspace(-9,9,18001)
        p = normal(x)
        lost = np.trapezoid(np.maximum(p-normal(d),0),x)
        assert abs(lost-clipped(d)) < 1e-7
        cases.append(dict(shift_sigma=d,min_loss=clipped(d),quadrature=lost))
    p = np.array([.1,.3,.45,.15])
    target = 1
    perm = np.eye(len(p)) - np.eye(len(p))[target]
    sol = linprog(-np.ones(len(p)),A_ub=perm,b_ub=np.zeros(len(p)),
                  bounds=list(zip(np.zeros(len(p)),p)))
    assert sol.success and abs(1+sol.fun - np.maximum(p-p[target],0).sum())<1e-12
    # Moving a near-degenerate competing mode costs arbitrarily little even at large distance.
    return dict(gaussian=cases,finite_bins=dict(control=p.tolist(),target=target,retained=sol.x.tolist()),
                double_peak=dict(separation_meV=100,control=[.50001,.49999],tie_loss=.00002))


def common_line(disorder,width,shift,step):
    span = np.ceil((7*disorder+5*width)/step)
    energy = np.arange(-span,span+1)*step
    mass = ndtr((energy+step/2)/disorder)-ndtr((energy-step/2)/disorder)
    keep = mass > 1e-15
    mass,energy = mass[keep],energy[keep]
    mass /= mass.sum()
    y = -shift
    # Include the target (continuous), every sampled channel and exact stationarity.
    channels = np.unique(np.r_[energy,y])
    kernel = normal((channels[:,None]-energy)/width)/width
    target = normal((y-energy)/width)/width
    derivative = (energy-y)*target/width**2
    # Variables are retained masses with componentwise upper limits.
    lp = linprog(-np.ones(len(mass)), A_ub=(kernel-target)*width,
                 b_ub=np.zeros(len(channels)), A_eq=derivative[None,:]*width**2,
                 b_eq=[0.], bounds=list(zip(np.zeros(len(mass)),mass)),method='highs',
                 options=dict(primal_feasibility_tolerance=1e-9,dual_feasibility_tolerance=1e-9))
    if not lp.success:
        raise RuntimeError(lp.message)
    # Fractional knapsack, derivative constraint only. Remove most positive slopes first.
    required = derivative@mass
    budget = required
    cost = 0.
    for i in np.argsort(-derivative):
        if budget <= 1e-14:
            break
        removed = min(mass[i],budget/derivative[i])
        cost += removed
        budget -= derivative[i]*removed
    assert abs(budget)<1e-12 and 1+lp.fun+2e-7>=cost
    peak_at_y = target@lp.x
    refined = np.arange(-5*disorder,5*disorder+step/8,step/8)
    heights = normal((refined[:,None]-energy)/width)@lp.x/width
    total_width = np.hypot(disorder,width)
    lower = width**2*abs(y)/total_width**3 * exp((1-(y/total_width)**2)/2)
    return dict(site_sigma=disorder,line_sigma=width,shift=shift,step=step,
                photon_loss=clipped(abs(y)/total_width),derivative_bound=lower,
                knapsack=cost,global_channel_lp=1+lp.fun,
                refined_peak_excess_fraction=max(0.,heights.max()/peak_at_y-1))


def optical_limits():
    return [common_line(20.,w,d,step) for w in (5.,10.,20.)
            for d in (1.,5.,10.,20.) for step in (1.,.5)]


if __name__=="__main__":
    for name,value in [("photon-clipping",photon_clipping()),("line-deletion",optical_limits())]:
        (OUT/(name+".json")).write_text(json.dumps(value,indent=2,allow_nan=False)+"\n")
