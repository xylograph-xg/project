"""Replay directed S10 in microseconds and isolate the entry edges feeding T2."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json
import math
from pathlib import Path

import numpy as np

SOURCE = Path(__file__).resolve().parent
from theory_lab.cross_material_kinetics.paths import RUN as PREVIOUS
from theory_lab.cross_material_kinetics.window import bin_signal, lifetime, modes, project

RUN = PREVIOUS.parent / "morning-20261203"
STATES = ("S1", "S2", "T1", "T2")
INPUT = PREVIOUS.parent.parent / "triplet-exchange-response/rates-input.json"


def generator(jumps, loss):
    return np.diag(jumps.sum(axis=0) + loss) - jumps


def read_model(name):
    table = json.loads(INPUT.read_text())["materials"][name]
    rad, nr1, nr2 = {"DQAO": (6.46e7, 1.88e7, 1.12e6),
                       "DABNA-1": (9.05e7, 2.02e7, 5.88e6)}[name]
    jumps = np.zeros((4, 4))
    for edge, rate in table["internal"].items():
        start, end = edge.split("-")
        jumps[STATES.index(end), STATES.index(start)] = rate * 1e-6
    loss = np.array([rad + nr1, nr2, *table["triplet_loss"]]) * 1e-6
    return jumps, loss, np.array([rad * 1e-6, 0., 0., 0.])


def fit(K, op, bounds):
    start = np.eye(len(K))[0]
    pole, amp = modes(K, start, op)
    bins = bin_signal(pole, amp, bounds, [0.], [1.])
    return float(lifetime(bins, (bounds[:-1] + bounds[1:]) / 2))


def audit(name):
    jumps, loss, op = read_model(name)
    K = generator(jumps, loss)
    branch = jumps[:3, 3] / K[3, 3]
    induced = np.outer(branch, jumps[3, :3])
    np.fill_diagonal(induced, 0)
    bounds = np.arange(1., 31.)
    static, _, read, _ = project(K, 3, np.eye(4)[0], op)
    base = generator(jumps[:3, :3], loss[:3])
    assert np.allclose(base + generator(induced, np.zeros(3)), static)
    values = {}
    for mask in itertools.product((False, True), repeat=3):
        updated = jumps[:3, :3] + induced * np.array(mask)
        values[mask] = fit(generator(updated, loss[:3]), read, bounds)
    shares = np.zeros(3)
    for perm in itertools.permutations(range(3)):
        active = [False] * 3
        for j in perm:
            before = values[tuple(active)]
            active[j] = True
            shares[j] += (values[tuple(active)] - before) / math.factorial(3)
    all_on, all_off = (True,) * 3, (False,) * 3
    assert np.isclose(sum(shares), values[all_on] - values[all_off])
    # Probability S2 reaches S1 before another triplet or ground-state loss.
    # Static probability instead ignores the compressed S2->T2->S2 self-return.
    out = {}
    for key, A in {"hard": base, "static": static, "full": K}.items():
        out[key] = {
            "primary_us": fit(A, op[:len(A)], bounds),
            "common_window_us": fit(A, op[:len(A)], np.arange(10., 101., 5.)),
            "total_fluorescence": float(op[:len(A)] @ np.linalg.solve(A, np.eye(len(A))[0])),
            "next_S1_from_S2": float(-A[0, 1] / A[1, 1]),
        }
    return {
        "candidate": "T2", "states": STATES, "source": name,
        "T2_dwell_fs": 1e9 / K[3, 3], "T2_exit_probabilities": branch.tolist(),
        "induced_off_diagonal_per_us": induced.tolist(), "predictions": out,
        "subsets_us": {" ".join(s for s, on in zip(STATES, m) if on) or "none": v
                       for m, v in values.items()},
        "shapley_lifetime_us_by_origin": dict(zip(STATES[:3], shares)),
    }


if __name__ == "__main__":
    output = [audit(name) for name in ("DQAO", "DABNA-1")]
    (RUN / "channel-audit.json").write_text(json.dumps(output, indent=2) + "\n")
