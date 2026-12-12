"""Optical pulse and killed-chain responses. All times are microseconds."""

import numpy as np
from scipy.linalg import eig


def project(K, hidden, initial, outlet):
    """Column convention p'=-Kp. An eliminated initial state can exit at time zero."""
    h = [hidden]
    keep = [i for i in range(len(K)) if i != hidden]
    inv = 1 / K[hidden, hidden]
    to_keep = -K[np.ix_(keep, h)] * inv
    from_keep = -K[np.ix_(h, keep)]
    return (
        K[np.ix_(keep, keep)] - to_keep @ from_keep,
        initial[keep] + to_keep[:, 0] * initial[hidden],
        outlet[keep] + outlet[hidden] * inv * from_keep[0],
        outlet[hidden] * inv * initial[hidden],
    )


def modes(K, initial, readout):
    s, W = eig(K)
    assert np.max(abs(s.imag)) < 1e-7 and min(s.real) > 0
    ix = s.real.argsort()
    return s.real[ix], ((readout @ W) * np.linalg.solve(W, initial)).real[ix]


def first_metrics(K, initial, outlet, atom=0.0):
    v = np.linalg.solve(K, initial)
    success = outlet @ v + atom
    pole, density = modes(K, initial, outlet)
    return dict(
        success=float(success),
        conditional_us=float(outlet @ np.linalg.solve(K, v) / success),
        pole_per_us=float(pole[0]),
        atom=float(atom),
        poles_per_us=pole.tolist(),
        flux_amplitudes_per_us=density.tolist(),
        slow_success_tail_fraction=float(density[0] / pole[0] / success),
        slow_flux_per_us=float(density[0]),
    )


def bin_signal(poles, weights, bounds, delays, mass, period=None):
    # Exact rectangular bin integrals. Periodic steady state adds preceding optical pulses.
    result = np.zeros(len(bounds) - 1)
    for shift, w in zip(delays, mass):
        a = np.maximum(0, bounds[:-1] - shift)
        b = np.maximum(0, bounds[1:] - shift)
        add = (
            np.exp(-a[:, None] * poles) * (-np.expm1(-(b - a)[:, None] * poles)) / poles
        )
        if period:
            lo = bounds[:-1] - shift + period
            prev = np.exp(-lo[:, None] * poles) * (
                -np.expm1(-np.diff(bounds)[:, None] * poles)
            )
            add += prev / (-np.expm1(-period * poles)) / poles
        result += w * (add @ weights) / np.diff(bounds)
    return result


def lifetime(y, centres):
    return -1 / np.polyfit(centres, np.log(y), 1)[0]
