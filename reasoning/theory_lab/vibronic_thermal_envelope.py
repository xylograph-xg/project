"""Sharp upper bounds on Lorentzian-broadened Condon density from one thermal moment.

x is the released vibronic energy, y = beta*x, and b = Z_final / Z_initial.
The expectation of exp(y) under normalized initial FC weights is b.
"""
from math import exp, log, pi, sqrt
from research_paths import RESEARCH
import json

import numpy as np
from scipy.optimize import brentq


RUN = RESEARCH / "triplet-vibronic-balance"
KBT = 8.617333262e-5 * 300.
CM_EV = 1.239841984332e-4
CRITICAL = sqrt(6*sqrt(3)-9)


def height(y, g):
    return g*g/(y*y+g*g)


def slope(y, g):
    return -2*g*g*y*exp(-y)/(y*y+g*g)**2


def contacts(g):
    """Return log moment abscissae of the common tangent on the uphill side."""
    if g <= 0:
        raise ValueError('positive width required')
    if g >= CRITICAL:
        return None
    roots = sorted(float(x.real) for x in np.roots([1.,3.,g*g,-g*g]) if x.real < 0)
    left, right = roots
    lo = min(-45., 5*log(g)-45.)

    def tangencies(m):
        yl = brentq(lambda y:slope(y,g)-m, lo,left,xtol=1e-14)
        yr = brentq(lambda y:slope(y,g)-m, right,0.,xtol=1e-15)
        return yl,yr

    def intercept_difference(m):
        yl,yr=tangencies(m)
        return height(yl,g)-height(yr,g) + m*(exp(yr)-exp(yl))

    m = brentq(intercept_difference,slope(left,g),slope(right,g),xtol=1e-13)
    return tangencies(m)


def envelope(y, g, touch):
    if y>=0:
        return 1.
    if touch is None or y<=touch[0] or y>=touch[1]:
        return height(y,g)
    left,right=touch
    return height(left,g)+slope(left,g)*(exp(y)-exp(left))


def max_uphill_gap(density,gamma,beta):
    if density <= 0:
        return None
    wanted=density*pi*gamma
    if wanted>1:
        raise ValueError('observed lower density exceeds Lorentz peak')
    g=gamma*beta
    touch=contacts(g)
    outside=g*sqrt(1/wanted-1)
    if touch is None or -outside<=touch[0] or -outside>=touch[1]:
        return outside/beta
    # Solve the chord directly in exp(y); the original point is below the chord.
    left,_=touch
    t=exp(left)+(wanted-height(left,g))/slope(left,g)
    return -log(t)/beta


def study():
    regimes={}
    for cm in (1.,10.,40.,100.,200.,250.,500.):
        g=cm*CM_EV/KBT
        touch=contacts(g)
        regimes[cm]=dict(g=g,contacts_in_thermal_units=touch,
                         exact_far_uphill_floor_eV= -touch[0]*KBT if touch else 0.)
    reported=json.loads((RUN/'moments.json').read_bytes())
    gamma=10*CM_EV;g=gamma/KBT;touch=contacts(g)
    items={}
    for name,channels in reported.items():
        items[name]={}
        for key,row in channels.items():
            released=row['energy_gap_eV']
            gap=-released
            lo,hi=row['inferred_density_per_eV']
            bound=envelope(released/KBT,g,touch)/(pi*gamma)
            maxgap=max_uphill_gap(lo,gamma,1/KBT)
            items[name][key]=dict(gap_if_equal_vibrational_free_energies_eV=gap,
                                  density_ceiling_per_eV=bound,lower_over_ceiling=lo/bound,
                                  largest_compatible_uphill_free_energy_eV=maxgap)
    return dict(g_critical=CRITICAL,regimes=regimes,material=items)


if __name__=='__main__':
    print(json.dumps(study(),indent=2,allow_nan=False))
