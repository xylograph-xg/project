"""Reproduce finite-lifetime, survival-selection and thermal spectral-order checks."""
import json
from math import exp
from research_paths import RESEARCH
from statistics import NormalDist

import numpy as np
from scipy.integrate import quad
from scipy.linalg import expm, eigvalsh
from scipy.optimize import linprog
from scipy.special import logsumexp

OUT = RESEARCH / "exciton-energy-statistics"
NORMAL = NormalDist()


def steady(generator, losses, injection):
    population = np.linalg.solve(np.diag(losses) - generator, injection)
    return population / population.sum()


def lifetime_checks():
    # Columns label the departure state. The stationary high-energy fraction is 1/4.
    generator = np.array([[-1., 3.], [1., -3.]])
    pi = np.array([.75, .25])
    injection = np.array([0., 1.])
    rate = 1.
    observed = steady(generator, [rate, rate], injection)
    propagated = quad(lambda age: exp(-age) * (expm(age * generator) @ injection)[1],
                      0, 40, epsabs=1e-13)[0]
    assert abs(observed[1] - .4) < 1e-12 and abs(propagated - .4) < 1e-10
    losses = np.array([1., 4.])
    biased = steady(generator, losses, pi)
    matched = steady(generator, losses, pi * losses)
    assert abs(biased[1] - .25) > .05 and np.allclose(matched, pi)
    rng = np.random.default_rng(121)
    ratios = []
    for size in (3, 5, 8):
        for _ in range(12):
            target = rng.dirichlet(np.ones(size))
            flux = rng.uniform(.01, .1, (size, size))
            flux = (flux + flux.T) / 2
            kernel = flux / target
            kernel -= np.diag(kernel.sum(axis=0))
            root = np.sqrt(target)
            gap = eigvalsh(-kernel * root[None, :] / root[:, None])[1]
            source = rng.dirichlet(np.ones(size))
            loss = rng.uniform(.1, 5)
            result = steady(kernel, np.full(size, loss), source)
            bound = loss / (loss + gap) * np.linalg.norm((source - target) / root)
            ratios.append(float(np.linalg.norm((result - target) / root) / bound))
    assert max(ratios) <= 1 + 1e-10
    return dict(stationary_high=float(observed[1]), age_integral=propagated,
                thermal_injection_selective_loss_high=float(biased[1]),
                matched_injection_high=float(matched[1]), networks=len(ratios), max_ratio=max(ratios))


def lowest_survivor_mean(energies, initial, survival):
    remaining = survival
    moment = 0.
    for i in np.argsort(energies):
        mass = min(remaining, initial[i])
        moment += energies[i] * mass
        remaining -= mass
    return moment / survival


def selection_checks():
    energies = np.array([-3., -1., 2., 7.])
    initial = np.array([.1, .35, .4, .15])
    cases = []
    for survival in (.1, .2, .5, .8, .95):
        bound = lowest_survivor_mean(energies, initial, survival)
        lp = linprog(energies, A_eq=[np.ones(4)], b_eq=[survival],
                     bounds=[(0, m) for m in initial])
        assert lp.success and abs(lp.fun / survival - bound) < 1e-12
        cut = NORMAL.inv_cdf(survival)
        shift = NORMAL.pdf(cut) / survival
        by_integral = quad(lambda z: z * NORMAL.pdf(z), -np.inf, cut)[0] / survival
        assert abs(shift + by_integral) < 1e-10
        cases.append(dict(survival=survival, sigma_units=shift, conditional_meV_sigma43=43*shift))
    return cases


def spectral_checks():
    # Fixed state energies and optical weights, shared 8 meV Gaussian response.
    energy = np.array([0., 8., 19., 39.])
    weights = np.array([1., 5., 2., 8.])
    detector = np.linspace(-40, 95, 2701)
    def log_spectrum(kT, shift):
        response = -.5*((detector[:, None] - energy - shift) / 8.)**2
        return logsumexp(np.log(weights) - energy / kT + response, axis=1)
    cold, hot = log_spectrum(4., 0.), log_spectrum(18., 0.)
    increment = np.max(np.diff(cold - hot))
    modes = [float(detector[np.argmax(s)]) for s in (cold, hot, log_spectrum(4., 30.))]
    assert increment < 1e-10 and modes[0] <= modes[1] < modes[2]
    return dict(largest_log_ratio_step=float(increment), cold_hot_shifted_cold_modes_meV=modes)


def hidden_site_check():
    energy = np.array([-20., 0., 0., 20.])  # meV
    pi = np.array([4., 2., 2., 1.]) / 9
    kernel = np.zeros((4, 4))
    for source, target, rate in ((1, 0, 4.), (1, 3, .2), (2, 0, .2), (2, 3, 4.)):
        kernel[target, source] = rate
        kernel[source, target] = rate * pi[source] / pi[target]
    kernel -= np.diag(kernel.sum(axis=0))
    assert np.allclose(kernel * pi, (kernel * pi).T)
    slopes = (energy @ kernel)[[1, 2]]
    propagated = energy @ expm(.001 * kernel)[:, [1, 2]]
    assert np.allclose(slopes, [-76., 76.]) and propagated[0] < 0 < propagated[1]
    return dict(generator_per_us=kernel.tolist(), slopes_meV_per_us=slopes.tolist(),
                mean_meV_at_one_ns=propagated.tolist(),
                cold_bin_growth_range_per_us=sorted(kernel[0, [1, 2]].tolist()))


if __name__ == "__main__":
    results = dict(lifetime=lifetime_checks(), selection=selection_checks(), spectral=spectral_checks(),
                   hidden_sites=hidden_site_check())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "checks.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(results, ensure_ascii=False, indent=2))
