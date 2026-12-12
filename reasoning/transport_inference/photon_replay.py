"""Generate binned Poisson arrival histograms to check local design power."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.linalg import eigh
from scipy.stats import norm

from . import OUT
from .dose_checks import aperture, pair_value
from .interventions import settings
from .slabs import optical_depth


def histograms(diff, local):
    h, m, p, c = aperture(diff)
    edges = np.r_[0.0, np.geomspace(3.0e-6, 320.0, 1500)]
    center = (edges[1:] + edges[:-1]) / 2
    table = []
    exact = []
    states = (
        [(i, j) for i, j in ((0, 0), (-1, -1), (0, -1), (-1, 0))]
        if local
        else settings(2)
    )
    for state in states:
        source = p.copy()
        detect = c.copy()
        loss = np.full(len(m), 0.15)
        if local:
            source[:] = 0.0
            source[state[0]] = 1.0
            detect[:] = 0.0
            detect[state[1]] = 1.0
        else:
            loss[[0, -1]] += 4 * np.array(state) / m[[0, -1]]
        vals, vec = eigh(h / np.sqrt(m[:, None] * m[None, :]) + np.diag(loss))
        amps = ((source / np.sqrt(m)) @ vec) * ((detect / np.sqrt(m)) @ vec)
        mass = (amps / vals) @ (
            np.exp(-vals[:, None] * edges[:-1])
            * (-np.expm1(-vals[:, None] * np.diff(edges)))
        )
        assert mass.min() > -1e-13
        table.append(np.maximum(mass, 0.0))
        exact.append([sum(amps / (vals + s)) for s in (0.02, 0.18, 0.65)])
    weights = np.exp(-center[:, None] * np.array([0.02, 0.18, 0.65]))
    table = np.array(table)
    discretization = np.max(abs(table @ weights / np.array(exact) - 1))
    assert discretization < 1e-4
    return table, weights, discretization


def simulate(diff, local, photons, cutoffs, rng, repeats=2400):
    mass, weights, err = histograms(diff, local)
    mean = mass * (photons / mass.sum())
    observed = []
    for _ in range(repeats // 60):
        y = np.array([rng.poisson(row, (60, len(row))) @ weights for row in mean])
        with np.errstate(invalid="ignore", divide="ignore"):
            g = y[2] * y[3] / (y[0] * y[1]) if local else pair_value(y)
            z = optical_depth(g)
            residual = (
                z[:, 1]
                - (0.65 - 0.18) / (0.65 - 0.02) * z[:, 0]
                - (0.18 - 0.02) / (0.65 - 0.02) * z[:, 2]
            )
        observed.extend(residual)
    val = np.array(observed)
    valid = np.isfinite(val)
    return dict(
        expected_photons=photons,
        trials=len(val),
        valid=int(sum(valid)),
        fraction_above={
            k: float(np.mean(valid & (val > c))) for k, c in cutoffs.items()
        },
        median=float(np.median(val[valid])) if any(valid) else None,
        quadrature_relative_error=err,
    )


def main():
    rng = np.random.default_rng(39917)
    dot = json.loads((OUT / "endpoint-photons.json").read_text())
    seven = json.loads((OUT / "dose-checks.json").read_text())["count_budgets"][2]
    rows = {}
    for local, design, budget in [
        (True, dot, dot["local_N_equal"]),
        (False, seven, seven["layered"]["local_N_equal"]),
    ]:
        tag = "endpoint" if local else "seven"
        for n in [round(budget)] if local else [round(budget), 10000]:
            ref = design["homogeneous"]
            cutoff = ref["chord"] + norm.ppf(0.95) * np.sqrt(
                ref["var_times_total_equal"] / n
            )
            for kind, diff in [("null", (9.0, 9.0)), ("alt", (9.0, 1.0))]:
                rows[f"{tag}/{n}/{kind}"] = simulate(
                    diff, local, n, {"nominal": cutoff}, rng
                )
                print(
                    tag,
                    n,
                    kind,
                    rows[f"{tag}/{n}/{kind}"]["fraction_above"],
                    flush=True,
                )
    (OUT / "photon-replay.json").write_text(
        json.dumps(rows, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
