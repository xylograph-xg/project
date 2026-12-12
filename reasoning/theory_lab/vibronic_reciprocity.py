"""Thermal free-energy intervals from two absolute Lorentzian-broadened FC densities.

The released free energy is F_initial-F_final. All energies and linewidths use
the same unit. Each density is per unit energy, normalized to a complete FC sum.
"""
from math import exp, isfinite, log, pi, sqrt

import numpy as np
from scipy.optimize import brentq


def signal_detuning(density, gamma):
    if gamma <= 0 or not (0 < density <= (1+1e-14)/(pi*gamma)):
        raise ValueError('positive linewidth and density within the Lorentzian peak required')
    return sqrt(max(0., gamma/(pi*density)-gamma**2))


def release_interval(forward, backward, gamma, thermal_energy):
    """Outer interval for a pair of nonzero, uncensored FC densities."""
    if thermal_energy <= 0:
        raise ValueError('positive temperature required')
    apparent = thermal_energy*log(forward/backward)
    return (apparent-signal_detuning(forward,gamma),
            apparent+signal_detuning(backward,gamma))


def rounded_interval(first, second, gamma, thermal_energy):
    """Wide intervals and a censored zero are propagated without inventing a rate."""
    peak = 1/(pi*gamma)
    a,b = (tuple(float(i) for i in pair) for pair in (first,second))
    for low,high in (a,b):
        if not (isfinite(low) and low >= 0 and low <= high and low <= peak and high>0):
            raise ValueError('empty positive density interval')
    av,bv=min(peak,a[1]),min(peak,b[1])
    lo = thermal_energy*log(a[0]/bv)-signal_detuning(a[0],gamma) if a[0]>0 else None
    hi = thermal_energy*log(av/b[0])+signal_detuning(b[0],gamma) if b[0]>0 else None
    return lo,hi


def lower_bound_sequence(forward, backward, gamma, thermal_energy, high_detuning):
    """Construct positive two-line Condon spectra approaching the lower bound for A>B.

    Work in logarithms for the rare high-energy line. The returned weights
    belong to the original initial thermal measure, before line-shape weighting.
    """
    if not 0 < backward < forward < 1/(pi*gamma):
        raise ValueError('requires 0 < B < A < peak')
    a,b=(signal_detuning(v,gamma) for v in (forward,backward))
    y=high_detuning
    if y<=b:raise ValueError('high detuning must exceed both rms scales')
    d2=b*b-a*a
    def residual(log_delta):
        delta=exp(log_delta)
        x=-sqrt(max(0.,a*a-delta))
        return (log_delta-log(d2+delta)-log((y*y-a*a)/(y*y-b*b))+
                (y-x)/thermal_energy)
    top=log(a*a)
    bottom=min(top-20.,log(d2)-(y+a)/thermal_energy-5.)
    if residual(top)<=0:
        raise ValueError('choose a larger detuning for this approximating sequence')
    delta=exp(brentq(residual,bottom,top))
    x=-sqrt(max(0.,a*a-delta))
    # w is the signal-weighted forward probability of line y.
    logw=log(delta)-log(y*y-a*a+delta)
    w=exp(logw)
    line=np.array([x,y])
    log_signal=np.array([np.log1p(-w),logw])
    L=gamma/(pi*(line**2+gamma**2))
    log_prior=log(forward)+log_signal-np.log(L)
    release=thermal_energy*float(np.logaddexp.reduce(log_prior+line/thermal_energy))
    forward_check=float(np.sum(np.exp(log_prior)*L))
    backward_check=float(np.sum(np.exp(log_prior+(line-release)/thermal_energy)*L))
    return dict(detuning=line.tolist(),log_initial_probability=log_prior.tolist(),
                released_free_energy=release,recovered_densities=[forward_check,backward_check])
