"""Sharp bounds for the inverse mean first RISC time in a reversible triplet manifold."""

import numpy as np
from scipy.optimize import brentq


def _population(values, shape):
    population = np.asarray(values, dtype=float)
    if population.shape != shape or np.any(~np.isfinite(population)) or np.any(population < 0):
        raise ValueError("a finite nonnegative population is required for every state")
    total = population.sum()
    if not np.isclose(total, 1.0, rtol=1e-10, atol=1e-14):
        raise ValueError("population must sum to one")
    return population / total


def reset_effective(rates, equilibrium, relaxation, initial=None):
    """Inverse mean first escape time when Poisson events resample the internal state."""
    rates = np.asarray(rates, dtype=float)
    if rates.ndim != 1 or np.any(~np.isfinite(rates)) or np.any(rates < 0):
        raise ValueError("rates must be a vector of finite nonnegative values")
    if not np.isfinite(relaxation) or relaxation < 0:
        raise ValueError("relaxation rate must be finite and nonnegative")
    equilibrium = _population(equilibrium, rates.shape)
    initial = equilibrium if initial is None else _population(initial, rates.shape)

    if relaxation == 0:
        occupied = initial > 0
        if np.any(rates[occupied] == 0):
            return 0.0
        return float(1 / (initial[occupied] @ (1 / rates[occupied])))

    # This form avoids subtracting two nearly equal rates in the fast-relaxation limit.
    residence = 1 / (relaxation + rates)
    return float((equilibrium @ (rates * residence)) / (initial @ residence))


def required_relaxation(rates, equilibrium, tolerance):
    """Smallest internal spectral gap guaranteeing the specified fractional accuracy.

    Accuracy is measured relative to the arithmetic thermal rate, starting in equilibrium.
    A complete-reset generator attains the worst case for each given spectral gap.
    """
    if not 0 < tolerance < 1:
        raise ValueError("tolerance must lie strictly between zero and one")
    static = reset_effective(rates, equilibrium, 0)
    rates = np.asarray(rates, dtype=float)
    equilibrium = _population(equilibrium, rates.shape)
    mean = float(equilibrium @ rates)
    target = (1 - tolerance) * mean
    if static >= target:
        return 0.0

    def residual(relaxation):
        return reset_effective(rates, equilibrium, relaxation) - target

    variance = float(equilibrium @ (rates - mean) ** 2)
    upper = max(mean, variance / (tolerance * mean))
    return brentq(residual, 0, upper * (1 + 2e-10), xtol=max(np.finfo(float).tiny, mean * 1e-13))
