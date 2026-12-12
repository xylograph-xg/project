"""Endpoint transport in a reflecting slab with piecewise constant material properties."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from math import factorial

import numpy as np
from scipy.integrate import solve_ivp
from scipy.linalg import solve_banded

from . import OUT
from .interventions import measure, recover


def stiffness(lengths, conductivity, storage, loss, shift):
    """Exact nodal Dirichlet-to-Neumann assembly, including both outer endpoints."""
    count = len(lengths)
    result = np.zeros((count + 1, count + 1))
    for j, length in enumerate(lengths):
        rate = storage[j] * (loss[j] + shift)
        argument = length * np.sqrt(rate / conductivity[j])
        impedance = np.sqrt(conductivity[j] * rate)
        diag = impedance / np.tanh(argument)
        off = -impedance / np.sinh(argument)
        result[j : j + 2, j : j + 2] += [[diag, off], [off, diag]]
    return result


def endpoint(green):
    return green[0, -1] * green[-1, 0] / (green[0, 0] * green[-1, -1])


def optical_depth(gamma):
    return np.arccosh(1 / np.sqrt(gamma)) ** 2


def finite_volume(lengths, conductivity, storage, loss, shift, per_layer):
    """Piecewise uniform linear resistance links and lumped mass at dual cells."""
    dx = np.repeat(lengths / per_layer, per_layer)
    links = np.repeat(conductivity, per_layer) / dx
    reaction = np.repeat(storage * (loss + shift), per_layer) * dx / 2
    diag = np.r_[0.0, links + reaction] + np.r_[links + reaction, 0.0]
    band = np.array([np.r_[0.0, -links], diag, np.r_[-links, 0.0]])
    source = np.zeros((len(diag), 2))
    source[0, 0] = source[-1, 1] = 1.0
    return solve_banded((1, 1), band, source)[[0, -1]]


def layer_curvature(lengths, conductivity, storage):
    """Expansion z(x)=linear*x - curvature*x^2. x=shift+constant killing."""
    resistance = np.sum(lengths / conductivity)
    coordinate = lengths / conductivity / resistance
    mass = resistance**2 * conductivity * storage
    linear = mass @ coordinate
    primitive = np.r_[0.0, np.cumsum((mass - linear) * coordinate)]
    a, b = primitive[:-1], primitive[1:]
    curvature = np.sum(coordinate * (a * a + a * b + b * b) / 3)
    return linear, curvature


def taylor(lengths, conductivity, storage):
    """Independent transfer matrix series through fourth order in sqrt(shift+loss)."""
    series = np.zeros((5, 2, 2))
    series[0] = np.eye(2)
    for length, coef, capacity in zip(lengths, conductivity, storage):
        time = length * np.sqrt(capacity / coef)
        edge = np.sqrt(coef * capacity)
        jump = np.array([[0.0, 1 / edge], [edge, 0.0]])
        layer = [
            time**j / factorial(j) * (jump if j % 2 else np.eye(2)) for j in range(5)
        ]
        series = np.array(
            [sum(layer[j] @ series[k - j] for j in range(k + 1)) for k in range(5)]
        )
    product = np.convolve(series[:, 0, 0], series[:, 1, 1])
    return product[2], product[2] ** 2 / 3 - product[4]


def slab_measure(lengths, conductivity, storage, loss, shift):
    h = stiffness(lengths, conductivity, storage, loss, shift)
    g = np.linalg.inv(h)
    sites = np.array([0, len(h) - 1])
    p = np.linspace(1.0, 0.4, len(h))
    c = np.linspace(0.2, 1.0, len(h)) ** 2
    # Absolute Robin speeds are fixed throughout the sweep.
    signal = measure(h, sites, np.array([2.0, 1.3]), p, c)
    gamma = 1 - recover(signal, 2)[(0, 1)]
    assert abs(gamma - endpoint(g)) < 1e-10
    return dict(
        shift=shift,
        gamma=gamma,
        z=optical_depth(gamma),
        left_green=g[0, 0],
        right_green=g[-1, -1],
    )


def bilayer_cases():
    rows = {}
    for name, lengths, diff in [
        ("A", [3.0, 2.0], [9.0, 1.0]),
        ("B", [5 / 7, 30 / 7], [25 / 49, 225 / 49]),
    ]:
        lengths, diff = np.array(lengths), np.array(diff)
        storage, loss = np.ones(2), np.full(2, 0.15)
        rows[name] = [
            slab_measure(lengths, diff, storage, loss, s)
            for s in (0.02, 0.18, 0.65, 1.0)
        ]
        rows[name + "_curvature"] = layer_curvature(lengths, diff, storage)
    np.testing.assert_allclose(
        [r["gamma"] for r in rows["A"]], [r["gamma"] for r in rows["B"]]
    )
    return rows


def random_media():
    rng = np.random.default_rng(20261202)
    rows = []
    for n in (2, 3, 6, 12):
        for _ in range(15):
            length = rng.uniform(0.5, 1.5, n) / n
            coef, capacity = np.exp(rng.uniform(-1.5, 1.5, (2, n)))
            loss = rng.uniform(0.03, 0.5, n)
            slope, curvature = layer_curvature(length, coef, capacity)
            calc = taylor(length, coef, capacity)
            np.testing.assert_allclose(calc, (slope, curvature), atol=4e-12, rtol=3e-12)
            s = np.array([0.04, 0.42, 1.3])
            z = []
            for shift in s:
                h = stiffness(length, coef, capacity, loss, shift)
                z.append(optical_depth(endpoint(np.linalg.inv(h))))
            gap = z[1] - np.interp(s[1], s[[0, 2]], np.array(z)[[0, 2]])
            assert gap >= -1e-11
            h = np.linalg.inv(stiffness(length, coef, capacity, loss, s[1]))
            fv = [
                abs(
                    endpoint(finite_volume(length, coef, capacity, loss, s[1], ref))
                    - endpoint(h)
                )
                for ref in (8, 16, 32)
            ]
            assert fv[-1] < fv[0]
            rows.append(
                dict(
                    n=n,
                    chord_gap=gap,
                    taylor_error=max(abs(calc[0] - slope), abs(calc[1] - curvature)),
                    fv_error=fv,
                )
            )
    return rows


def compensated_profile():
    """Independent ODE with a nonconstant conductivity and a compensating local loss."""
    b = 0.08
    k0 = 12.0

    def material(t):
        v = 2 * np.pi * t
        dx = 1 + b * (np.cos(v) - np.cos(2 * v))
        first = 2 * np.pi * b * (-np.sin(v) + 2 * np.sin(2 * v))
        second = (2 * np.pi) ** 2 * b * (-np.cos(v) + 4 * np.cos(2 * v))
        potential = second / (2 * dx) - first**2 / (4 * dx**2)
        return dx, dx**2, k0 - potential

    grid = np.linspace(0, 1, 1201)
    dx, coef, k = material(grid)
    result = []
    for s in (0.02, 0.18, 0.65, 2.0, 6.0):

        def ode(t, vector):
            dx, coef, k = material(t)
            system = np.array([[0.0, 1 / coef], [k + s, 0.0]])
            return (dx * system @ vector.reshape(2, 2)).ravel()

        sol = solve_ivp(
            ode, (0.0, 1.0), np.eye(2).ravel(), method="DOP853", atol=2e-13, rtol=2e-13
        )
        assert sol.success
        a, b0, c, d = sol.y[:, -1].reshape(2, 2).ravel()
        endpoint_green = np.array([[d, 1.0], [1.0, a]]) / c
        reference = np.linalg.inv(stiffness([1.0], [1.0], [1.0], [k0], s))
        error = np.max(abs(endpoint_green - reference))
        assert error < 2e-11
        result.append(dict(shift=s, green_error=error, gamma=endpoint(endpoint_green)))
    assert k.min() > 0.0
    return dict(
        conductivity_range=[coef.min(), coef.max()],
        killing_range=[k.min(), k.max()],
        length=np.trapezoid(dx, grid),
        values=result,
    )


def main():
    shifts = np.array([0.10, 0.35, 0.80])
    length, diff, k = 5.0, 9.0, 0.15
    sim = [
        slab_measure(
            np.full(5, length / 5), np.full(5, diff), np.ones(5), np.full(5, k), s
        )
        for s in shifts
    ]
    z = [r["z"] for r in sim]
    slope = (z[1] - z[0]) / (shifts[1] - shifts[0])
    d_est, k_est = length**2 / slope, z[0] / slope - shifts[0]
    np.testing.assert_allclose((d_est, k_est, z[2]), (diff, k, (k + shifts[2]) * slope))
    rows = dict(
        homogeneous=dict(length=length, diffusion=d_est, loss=k_est, rows=sim),
        bilayers=bilayer_cases(),
        varying=random_media(),
        compensated=compensated_profile(),
    )
    (OUT / "slab-checks.json").write_text(
        json.dumps(rows, indent=2, allow_nan=False) + "\n"
    )
    print("homogeneous", d_est, k_est, "compensated", rows["compensated"])


if __name__ == "__main__":
    main()
