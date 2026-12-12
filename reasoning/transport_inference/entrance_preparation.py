"""Reversible fixed-start round trips approximating finite atomic timing laws."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np

from .entrance_cycles import RUN


def network(times, probabilities, depth, exit_rate, backward_rate):
    """A contains the hub and arms. The only B vertex joins the tips."""
    if len(times) != len(probabilities) or not np.isclose(sum(probabilities), 1):
        raise ValueError("supply one normalized positive probability per arm")
    if min(*times, *probabilities, exit_rate, backward_rate) <= 0 or depth < 1:
        raise ValueError("times, masses, rates and depth must be positive")
    size = 2 + len(times) * depth
    c = np.zeros((size, size))
    mass = np.ones(size)
    for arm, (target, prob) in enumerate(zip(times, probabilities, strict=True)):
        previous = 0
        conductance = exit_rate * prob
        for stage in range(depth):
            node = 1 + arm * depth + stage
            c[previous, node] = c[node, previous] = conductance
            mass[node] = conductance / backward_rate
            conductance = mass[node] * depth / target
            previous = node
        c[previous, -1] = c[-1, previous] = conductance
    mass[-1] = c[-1].sum() / exit_rate
    jump = c / mass[:, None]
    np.testing.assert_allclose(mass[:, None] * jump, (mass[:, None] * jump).T)
    return jump - np.diag(jump.sum(axis=1))


def main():
    times = np.array([0.6, 1.8])
    probabilities = np.array([1 / 3, 2 / 3])
    weights = np.array([0.5, 1.0, 2.0])
    target = np.exp(-np.outer(weights, times)) @ probabilities
    rows = []
    for depth in (3, 8, 16, 32):
        fast, back = 100 * depth, 0.05 / depth
        q = network(times, probabilities, depth, fast, back)
        sub, absorb = -q[:-1, :-1], q[:-1, -1]
        measured = np.array(
            [
                np.linalg.solve(sub + s * np.eye(len(sub)), absorb)[0]
                * fast
                / (fast + s)
                for s in weights
            ]
        )
        direct = (fast / (fast + weights)) ** 2 * (
            (1 + np.outer(weights, times) / depth) ** (-depth) @ probabilities
        )
        # Couple independent backward Poisson clocks to the ideal forward path.
        coupling_bound = np.sum(
            probabilities * (1 - (1 + back * times / depth) ** (-depth))
        )
        assert np.max(abs(direct - measured)) <= coupling_bound
        rows.append(
            {
                "depth": depth,
                "states": len(q),
                "hub_and_b_exit_rate": fast,
                "backward_rate": back,
                "measured": measured.tolist(),
                "erlang_without_backtracking": direct.tolist(),
                "first_backward_jump_bound": float(coupling_bound),
                "max_abs_error_to_atoms": float(np.max(abs(target - measured))),
            }
        )
    errors = [row["max_abs_error_to_atoms"] for row in rows]
    assert np.all(np.diff(errors) < 0)
    receipt = {
        "times": times.tolist(),
        "probabilities": probabilities.tolist(),
        "weights": weights.tolist(),
        "target_laplace": target.tolist(),
        "checks": rows,
    }
    (RUN / "preparation-density.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(errors)


if __name__ == "__main__":
    main()
