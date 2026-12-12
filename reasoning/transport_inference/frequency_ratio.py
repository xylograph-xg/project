"""Finite-state bounds between two bounded Laplace observables of a commute."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.linalg import solve
from scipy.optimize import minimize

from . import OUT
from .commute import laplacian, path
from .laplace_bound import endpoint_dtn, target_transform


def lower_second(gamma, ratio, edges=None):
    t = np.arccosh(1 / np.sqrt(gamma))
    if edges is None:
        return np.cosh(np.sqrt(ratio) * t) ** -2
    return (
        np.cosh(2 * edges * np.arcsinh(np.sqrt(ratio) * np.sinh(t / (2 * edges)))) ** -2
    )


def terminal_functions(weights, mass, killing, s):
    h = laplacian(weights) + np.diag(mass * (killing + s))
    k, keep = endpoint_dtn(h, 0, len(h) - 1)
    t = np.arccosh(np.sqrt(k[0, 0] * k[1, 1]) / (-k[0, 1]))
    pair = np.ones((len(h), 2))
    pair[-1] = np.sqrt(k[0, 0] / k[1, 1]) * np.exp([t, -t])
    if len(keep):
        pair[keep] = solve(
            h[np.ix_(keep, keep)],
            -h[np.ix_(keep, [0, len(h) - 1])] @ pair[[0, -1]],
            assume_a="pos",
        )
    r = np.sqrt(pair[:, 0] * pair[:, 1])
    phi = np.log(pair[:, 0] / pair[:, 1]) / 2
    return t, r, phi


def nonlinear_energy(weights, ramp, t, check_phi):
    i, j = np.triu_indices(len(weights), 1)
    g = weights[i, j] * ramp[i] * ramp[j]

    def value(x):
        phi = np.r_[0.0, x, t]
        jumps = phi[i] - phi[j]
        return np.sum(4 * g * np.sinh(jumps / 2) ** 2)

    def gradient(x):
        phi = np.r_[0.0, x, t]
        flux = 2 * g * np.sinh(phi[i] - phi[j])
        select = np.bincount(i, flux, minlength=len(phi)) - np.bincount(
            j, flux, minlength=len(phi)
        )
        return select[1:-1]

    if len(weights) > 2:
        opt = minimize(
            value,
            np.linspace(0, t, len(weights))[1:-1],
            jac=gradient,
            method="BFGS",
            options={"gtol": 1e-9},
        )
        energy = opt.fun
    else:
        energy = value([])
    assert abs(energy - value(check_phi[1:-1])) <= 1e-8 * (1 + energy)
    return energy


def main():
    rng = np.random.default_rng(124099)
    rows = []
    equality = []
    for n in (2, 3, 5, 9, 15):
        for trial in range(18):
            if trial == 0:
                w = path(n)
                m = np.ones(n)
                m[[0, -1]] = 0.5
            else:
                upper = np.triu(
                    (path(n) + (rng.uniform(size=(n, n)) < 0.17))
                    * np.exp(rng.uniform(-2, 2, (n, n))),
                    1,
                )
                w = upper + upper.T
                m = np.exp(rng.uniform(-1.5, 1.5, n))
            killing = rng.uniform(0.02, 0.7, n) if trial % 2 else np.zeros(n)
            s1 = 0.07
            g1 = None
            for ratio in (1.0, 1.6, 4.0, 11.0):
                s = ratio * s1
                h = laplacian(w) + np.diag(m * (killing + s))
                gamma = target_transform(h, 0, n - 1) * target_transform(h, n - 1, 0)
                t, r, phi = terminal_functions(w, m, killing, s)
                assert abs(1 / np.cosh(t) ** 2 / gamma - 1) < 2e-10
                energy = nonlinear_energy(w, r, t, phi)
                penalty = 0.5 * np.sum(w * np.subtract.outer(r, r) ** 2) + np.sum(
                    m * killing * r * r
                )
                dual = (energy - penalty) / (m @ r**2)
                assert abs(dual - s) < 1e-8
                if g1 is None:
                    g1 = gamma
                else:
                    lower = lower_second(g1, ratio, n - 1)
                    assert gamma >= lower * (1 - 1e-10)
                    if trial == 0:
                        assert abs(gamma / lower - 1) < 1e-10
                        equality.append(dict(n=n, ratio=ratio, error=gamma / lower - 1))
                    rows.append(
                        dict(
                            n=n,
                            killed=bool(killing.any()),
                            ratio=ratio,
                            g1=g1,
                            g2=gamma,
                            bound=lower,
                            variational_error=abs(dual - s),
                        )
                    )
    # For a driven four-state ring of mean unit time the cycle is Erlang(4,4).
    ring = []
    for s in (0.1, 0.25, 0.5, 1.0, 2.0):
        g1, g4 = (1 + s / 4) ** -4, (1 + s) ** -4
        ring.append(dict(s=s, g1=g1, g4=g4, violation=lower_second(g1, 4.0) - g4))
    (OUT / "frequency-checks.json").write_text(
        json.dumps(
            dict(networks=rows, sharp=equality, driven=ring), indent=2, allow_nan=False
        )
        + "\n"
    )
    print(
        "checks",
        len(rows),
        "largest variational error",
        max(r["variational_error"] for r in rows),
        "largest sharp error",
        max(abs(r["error"]) for r in equality),
    )


if __name__ == "__main__":
    main()
