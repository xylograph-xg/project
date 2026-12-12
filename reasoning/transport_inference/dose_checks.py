"""Independent rank-two algebra, failure modes, and photon covariance for seven settings."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from itertools import product

import numpy as np
import mpmath as mp
import sympy as sp
from scipy.linalg import eigh
from scipy.stats import norm

from . import OUT
from .interventions import measure, operator, settings
from .slabs import optical_depth


def bvalue(y0, y1, y2):
    return ((y0 - y1) / (y1 - y2) - 1) / 2


def pair_value(values):
    y = dict(zip(settings(2), values))
    u = bvalue(y[0, 0], y[1, 0], y[2, 0])
    v = bvalue(y[0, 0], y[0, 1], y[0, 2])
    dressed = bvalue(y[1, 0], y[1, 1], y[1, 2])
    return (1 - dressed / v) * (1 + 1 / u)


def two_probe():
    rng = np.random.default_rng(218)
    rows = []
    for n in (3, 6, 10):
        for _ in range(20):
            rates = rng.uniform(0.08, 1.0, (n, n))
            np.fill_diagonal(rates, 0.0)
            h = operator(rates, rng.uniform(0.2, 1.3, n))
            g = np.linalg.inv(h)
            p, c = rng.uniform(0.1, 1.5, (2, 2, n))
            sites = [0, n - 1]
            strength = rng.uniform(0.3, 3.0, 2)

            def signal(d):
                shift = np.zeros(n)
                shift[sites] = d * strength
                return p @ np.linalg.solve(h + np.diag(shift), c.T)

            base = signal(np.zeros(2))
            du, dv, duv = [base - signal(np.array(d)) for d in ((1, 0), (0, 1), (1, 1))]
            b = np.array(
                [
                    bvalue(
                        base[0, 0],
                        signal(np.array(d))[0, 0],
                        signal(2 * np.array(d))[0, 0],
                    )
                    for d in ((1, 0), (0, 1))
                ]
            )
            ref = g[0, -1] * g[-1, 0] / (g[0, 0] * g[-1, -1])
            eta = 1 - np.linalg.det(du + dv) / np.linalg.det(duv)
            calc = eta / np.prod(b / (1 + b))
            condition = np.linalg.cond(duv)
            row = dict(nodes=n, error=abs(calc - ref), condition=condition)
            if condition > 1e4:
                with mp.workdps(60):
                    mh, mpump, mdet = map(lambda x: mp.matrix(x.tolist()), (h, p, c))

                    def exact(doses):
                        pert = mp.matrix(mh)
                        for site, z, dose in zip(sites, strength, doses):
                            pert[site, site] += mp.mpf(float(z)) * dose
                        return mpump * (pert**-1) * mdet.T

                    ref0 = exact((0, 0))
                    su, sv, both = [ref0 - exact(d) for d in ((1, 0), (0, 1), (1, 1))]
                    bare = [
                        bvalue(
                            ref0[0, 0],
                            exact(d)[0, 0],
                            exact(tuple(2 * z for z in d))[0, 0],
                        )
                        for d in ((1, 0), (0, 1))
                    ]
                    recovered = (1 - mp.det(su + sv) / mp.det(both)) / mp.fprod(
                        z / (1 + z) for z in bare
                    )
                    green = mh**-1
                    reference = (
                        green[0, n - 1]
                        * green[n - 1, 0]
                        / (green[0, 0] * green[n - 1, n - 1])
                    )
                    row["decimal_error"] = float(abs(reference - recovered))
                    assert row["decimal_error"] < 1e-48
            assert row["error"] < 1e-11 * (1 + condition)
            rows.append(row)
    # Independent polynomial identity for the two-by-two Woodbury middle block.
    a, b, c, d, alpha, beta = sp.symbols("a b c d alpha beta", nonzero=True)
    middle = sp.Matrix([[1 / alpha + a, b], [c, 1 / beta + d]])
    single = alpha * beta / ((1 + alpha * a) * (1 + beta * d))
    proof = sp.factor(1 - single * middle.det() - single * b * c)
    assert proof == 0
    return rows


def cross_audit():
    rng = np.random.default_rng(991)
    h = operator(np.ones((5, 5)) - np.eye(5), 0.4)
    p, c = rng.uniform(0.1, 1.5, (2, 5))
    alpha = np.array([2.3, 1.7])
    correct = measure(h, [0, 4], alpha, p, c)
    truth = pair_value(list(correct.values()))
    diffuse = np.array([[1.0, 0.0], [0.3, 0.0], [0.12, 0.12], [0.0, 0.3], [0.0, 1.0]])
    y = [
        p @ np.linalg.solve(h + np.diag(diffuse @ (alpha * d)), c) for d in settings(2)
    ]
    drift = [v * (1 + 0.005 * (d[0] * d[1])) for d, v in correct.items()]
    return dict(
        point=truth, wide_sinks=pair_value(y), combined_gain_shift=pair_value(drift)
    )


def aperture(diff):
    # Boundary pulses create positive density and collection over the entire sample.
    steps = 60
    dx = 5.0 / steps
    pos = np.linspace(0, 5.0, steps + 1)
    coef = np.where(pos[:-1] < 3.0, diff[0], diff[1])
    links = coef / dx
    base = (
        np.diag(np.r_[0.0, links] + np.r_[links, 0.0])
        - np.diag(links, 1)
        - np.diag(links, -1)
    )
    mass = np.full(steps + 1, dx)
    mass[[0, -1]] /= 2
    source = mass * (0.3 + np.exp(-pos / 1.8))
    source /= sum(source)
    detect = mass * (0.3 + np.exp(-(5 - pos) / 2.0))
    detect /= sum(detect)
    return base, mass, source, detect


def spectral_y(diff, strengths):
    h, m, p, c = aperture(diff)
    p, c = p / np.sqrt(m), c / np.sqrt(m)
    funcs = []
    for d in settings(2):
        rate = np.full(len(h), 0.15)
        rate[[0, -1]] += np.array(d) * strengths / m[[0, -1]]
        gen = h / np.sqrt(m[:, None] * m[None, :]) + np.diag(rate)
        ev, v = eigh(gen)
        amps = (p @ v) * (c @ v)

        def reading(s, energy=ev, amplitude=amps):
            return np.sum(amplitude / (np.asarray(s)[..., None] + energy), axis=-1)

        funcs.append(reading)
    return funcs


def error_budget(diff, strength):
    funcs = spectral_y(diff, np.array(strength))
    shifts = np.array([0.02, 0.18, 0.65])
    base = np.array([f(shifts) for f in funcs])
    frac = (shifts[1] - shifts[0]) / (shifts[2] - shifts[0])

    def chord(table):
        z = optical_depth(pair_value(table))
        return z[1] - (1 - frac) * z[0] - frac * z[2]

    center = chord(base)
    gradient = np.zeros_like(base)
    for i, j in product(range(7), range(3)):
        perturb = base.astype(complex)
        perturb[i, j] += 1e-20j
        gradient[i, j] = chord(perturb).imag / 1e-20
    # Independent Poisson arrival processes across states; within each state the
    # same photon contributes to all three weights. C_jk = integral exp[-(s_j+s_k)t] I(t)dt.
    var = np.array(
        [g @ f(shifts[:, None] + shifts[None, :]) @ g for f, g in zip(funcs, gradient)]
    )
    photons = np.array([f(0.0) for f in funcs])
    equal = sum(var) * sum(photons)
    efficient = np.sum(np.sqrt(photons * var)) ** 2
    return dict(
        strengths=strength,
        chord=center,
        var_times_total_equal=equal,
        var_times_total_optimal=efficient,
        optimal_photon_fractions=(
            np.sqrt(photons * var) / np.sum(np.sqrt(photons * var))
        ).tolist(),
    )


def main():
    tested = two_probe()
    wide = cross_audit()
    rows = []
    for strength in ([0.5, 0.5], [2.0, 1.3], [4.0, 4.0], [12.0, 12.0]):
        layered = error_budget((9.0, 1.0), strength)
        homogeneous = error_budget((9.0, 9.0), strength)
        # Normal approximation at the two point hypotheses, oracle allocation separately per model.
        for policy in ("equal", "optimal"):
            tag = "var_times_total_" + policy
            layered["local_N_" + policy] = (
                (
                    norm.ppf(0.95) * np.sqrt(homogeneous[tag])
                    + norm.ppf(0.80) * np.sqrt(layered[tag])
                )
                / (layered["chord"] - homogeneous["chord"])
            ) ** 2
        rows.append(dict(layered=layered, homogeneous=homogeneous))
    out = dict(
        two_probe=tested, symbolic_residual="0", failure=wide, count_budgets=rows
    )
    (OUT / "dose-checks.json").write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n"
    )
    print("two-probe max", max(r["error"] for r in tested), "failure cases", wide)
    print([(r["layered"]["chord"], r["layered"]["local_N_equal"]) for r in rows])


if __name__ == "__main__":
    main()
