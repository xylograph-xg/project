"""Run the two public experiments. No external model or experimental data required."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json

import numpy as np
from scipy.linalg import expm, solve

from theory_lab.kernel import HERE, Model
from theory_lab.reference import photon_counts


def hitting(jump, target):
    # First-step equations, with loss leading to a cemetery state of value zero.
    other = np.arange(len(jump)) != target
    h = np.ones(len(jump))
    h[other] = solve(np.eye(other.sum()) - jump[np.ix_(other, other)],
                     jump[other, target])
    return h


def network(config, seed):
    rng = np.random.default_rng(seed)
    rows = []
    for n in config["sizes"]:
        errors, values = [], []
        for _ in range(config["trials_per_size"]):
            rates = rng.uniform(0, 3, (n, n))  # source row, destination column
            np.fill_diagonal(rates, 0)
            losses = rng.uniform(0.1, 2, n)
            exits = rates.sum(axis=1) + losses
            matrix = np.diag(exits) - rates.T
            green = solve(matrix, np.eye(n))
            # Positive row gains (including radiative rate) and pulse doses per column.
            counts = (losses * rng.uniform(.1, .9, n))[:, None] * green * rng.uniform(.2, 4, n)
            q = counts[0, 1]*counts[1, 0] / (counts[0, 0]*counts[1, 1])
            jump = rates / exits[:, None]
            expected = hitting(jump, 0)[1] * hitting(jump, 1)[0]
            values.append(q)
            errors.append(abs(q - expected))
        assert min(values) >= 0 and max(values) < 1
        assert max(errors) < config["absolute_tolerance"]
        rows.append(dict(states=n, cases=len(errors), max_error=max(errors),
                         min_ratio=min(values), max_ratio=max(values)))
    # 0 and 1 are connected only through state 2. Every state has unit loss.
    rates = np.array([[0., 0., 1.], [0., 0., 1.], [1., 1., 0.]])
    green = solve(np.diag(1 + rates.sum(axis=1)) - rates.T, np.eye(3))
    indirect = green[0, 1]*green[1, 0]/(green[0, 0]*green[1, 1])
    assert abs(indirect - 1/25) < config["absolute_tolerance"]
    return dict(sweep=rows, zero_direct_edges_ratio=indirect)


def preparation(config):
    end = config["acquisition_s"]
    t = np.linspace(0, end, 201)
    rows = []
    for q in config["low_state_fractions"]:
        traces, areas, durations = [], [], []
        for key in ("A", "B"):
            m = Model(**config[key], H0=1-q, L0=q)
            matrix = np.array([[m.a+m.d, -m.u], [-m.d, m.b+m.u]])
            trace = np.array([m.rH*(expm(-matrix*s) @ [1-q, q])[0] for s in t])
            h, l, ph, _ = photon_counts(m, end)
            assert abs(h)+abs(l) < 1e-9
            traces.append(trace)
            areas.append(ph)
            durations.append(ph/trace[0] if trace[0] > 0 else None)
        norm_error = np.max(np.abs(traces[0]/areas[0] - traces[1]/areas[1]))
        rows.append(dict(q=q, photons_per_exciton=areas, area_over_initial_s=durations,
                         max_area_normalized_difference_per_s=norm_error))
    tol = config["absolute_tolerance"]
    assert np.allclose([row["area_over_initial_s"] for row in rows[:2]],
                       [[.3, .3], [.5, .4]], rtol=0, atol=tol)
    assert max(rows[i]["max_area_normalized_difference_per_s"] for i in (0, 2)) < tol
    assert rows[1]["max_area_normalized_difference_per_s"] > tol
    intervals = []
    for delta in config["mixed_fraction_error"]:
        bounds = [[(.3 + u/10*q/(1-q)) for q in (.5-delta, .5+delta)] for u in (2, 1)]
        intervals.append(dict(delta=delta, duration_intervals_s=bounds,
                              clearance_s=bounds[0][0]-bounds[1][1]))
    return dict(protocols=rows, purity_sensitivity=intervals,
                critical_fraction_error=(np.sqrt(2)-1)/(2*(np.sqrt(2)+1)))


if __name__ == "__main__":
    raw = (HERE / "public-trials.json").read_bytes()
    spec = json.loads(raw)
    print(json.dumps(dict(candidate_sha256=hashlib.sha256(raw).hexdigest(),
                          network=network(spec["network"], spec["seed"]),
                          preparation=preparation(spec["preparation"])), indent=2))
