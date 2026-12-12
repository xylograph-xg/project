"""Adjacent dwell times in a reversible partition, including sampled-time chains."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
import sympy as sy
from scipy.linalg import expm

from . import OUT
from .entrance_all_weights import all_frequencies

RUN = OUT.parent / "two-boundary-partitions"


def interval_kernel(physical, mass, start, target, weight, discrete):
    # Discrete: (I-P_XX+uI)^-1 P_XY. Continuous: (-Q_XX+sI)^-1 Q_XY.
    block = -physical[np.ix_(start, start)] + np.eye(len(start)) * int(discrete)
    exits = physical[np.ix_(start, target)]
    operator = block + weight * np.eye(len(start))
    transform = np.linalg.solve(operator, exits)
    f = transform.sum(axis=1)
    flux = exits.sum(axis=1) * mass[start]
    palm = flux / sum(flux)
    g = palm @ f
    derivative = -palm @ np.linalg.solve(operator, f)
    spectral_variance = g + weight * derivative - g * g
    conditional_variance = palm @ (f - g) ** 2
    assert spectral_variance >= conditional_variance - 1e-12
    return transform, f, palm, g, spectral_variance


def check(physical, mass, a, b, s, t, discrete):
    ka, fa, nu, ga, va = interval_kernel(physical, mass, a, b, s, discrete)
    kb, fb, _, gb, vb = interval_kernel(physical, mass, b, a, t, discrete)
    direct = (nu @ ka @ kb).sum()
    flux = mass[a, None] * physical[np.ix_(a, b)]
    joint = fa @ flux @ fb / flux.sum()
    bound = np.sqrt(max(0, va) * max(0, vb))
    assert abs(direct - joint) < 1e-12 and abs(joint - ga * gb) <= bound + 1e-12
    return float(abs(direct - joint)), float(bound - abs(joint - ga * gb))


def driven():
    # 0 short A, 1/2 long A, 3 short B, 4/5 long B.
    q = sy.zeros(6)
    for i, j, rate in [
        (0, 3, 2),
        (1, 2, 2),
        (2, 4, 1),
        (3, 0, 1),
        (3, 1, 1),
        (4, 5, 2),
        (5, 0, sy.Rational(1, 2)),
        (5, 1, sy.Rational(1, 2)),
    ]:
        q[i, j] = rate
    q -= sy.diag(*list(q * sy.ones(6, 1)))
    s, t = sy.symbols("s t")
    a, b = [0, 1, 2], [3, 4, 5]
    nu = sy.Matrix([[sy.Rational(1, 2), sy.Rational(1, 2), 0]])

    def leg(start, target, w):
        return (w * sy.eye(len(start)) - q.extract(start, start)).inv() * q.extract(
            start, target
        )

    joint = sy.factor((nu * leg(a, b, s) * leg(b, a, t) * sy.ones(3, 1))[0])
    assert joint.subs(t, 0).cancel() == 1 / (1 + s) and joint.subs(
        s, 0
    ).cancel() == 1 / (1 + t)
    gap = sy.factor(joint - 1 / ((1 + s) * (1 + t)))
    reverse = sy.factor(
        (nu * leg(a, b, 0) * leg(b, a, t) * leg(a, b, s) * sy.ones(3, 1))[0]
    )
    assert sy.factor(reverse - 1 / ((1 + s) * (1 + t))) == 0
    whole = sy.factor(joint.subs(t, s))
    return {
        "generator": str(q),
        "joint": str(joint),
        "covariance_transform": str(gap),
        "joint_after_reversal": str(reverse),
        "gap_1_1": str(gap.subs({s: 1, t: 1})),
        "duration_covariance": str(gap.diff(s, t).subs({s: 0, t: 0})),
        "cv2_round_trip": str(
            whole.diff(s, 2).subs(s, 0) / whole.diff(s).subs(s, 0) ** 2 - 1
        ),
        "all_single_cycle_pairs_n1": all_frequencies(whole, s, 1),
    }


def matrix_check(physical, mass, a, b, weights, discrete):
    flux = mass[a, None] * physical[np.ix_(a, b)]
    blocks = []
    fs = []
    for start, stop in ((a, b), (b, a)):
        calculations = [
            interval_kernel(physical, mass, start, stop, u, discrete) for u in weights
        ]
        fa = np.column_stack([c[1] - c[3] for c in calculations])
        fs.append(fa)
        block = int(discrete) * np.eye(len(start)) - physical[np.ix_(start, start)]
        gram = fa.T @ (mass[start, None] * block) @ fa / flux.sum()
        u, v = weights
        g, h = (c[3] for c in calculations)
        analytic = np.array(
            [
                [calculations[0][4], (v * h - u * g) / (v - u) - g * h],
                [(v * h - u * g) / (v - u) - g * h, calculations[1][4]],
            ]
        )
        np.testing.assert_allclose(gram, analytic, atol=2e-12)
        blocks.append(gram)
    cross = fs[0].T @ flux @ fs[1] / flux.sum()
    smallest = np.linalg.eigvalsh(np.block([[blocks[0], cross], [cross.T, blocks[1]]]))[
        0
    ]
    assert smallest >= -2e-12
    return float(smallest)


def reversible_observation():
    # Two visible colours have the same three microstates. At each colour
    # change the latent duration type is updated, then a fresh phase is drawn.
    half = sy.Rational(1, 2)
    l = sy.Matrix(
        [
            [sy.Rational(3, 2), 0, 0],
            [0, sy.Rational(5, 4), -1],
            [0, -sy.Rational(1, 16), sy.Rational(5, 4)],
        ]
    )
    enter = sy.Matrix([[1, 0, 0], [0, sy.Rational(11, 15), sy.Rational(4, 15)]])
    persistent = sy.Matrix([[3, 1], [1, 3]]) / 4
    types = sy.Matrix([[1, 0], [0, 1], [0, 1]])
    exits = l * sy.ones(3, 1)
    cross = sy.diag(*list(exits)) * types * persistent * enter
    q = (-l).row_join(cross).col_join(cross.row_join(-l))
    assert all((q[i, j] > 0) == (q[j, i] > 0) for i in range(6) for j in range(i))
    pi = q.T.nullspace()[0]
    pi /= sum(pi)
    logs = []
    for i in range(6):
        for j in range(i):
            if q[i, j]:
                plus, minus = pi[i] * q[i, j], pi[j] * q[j, i]
                logs.append((plus - minus) * sy.log(plus / minus))
    entropy = sum(logs)
    assert entropy > 0
    s, t = sy.symbols("s t")
    embedded = (l + s * sy.eye(3)).inv() * cross
    dwell = enter * (l + s * sy.eye(3)).inv() * exits
    marginal = sy.factor(sum(dwell) * half)
    assert marginal == 1 / (1 + s)
    joint = sy.factor(
        (
            sy.Matrix([[half, half]])
            * enter
            * embedded
            * embedded.subs(s, t)
            * sy.ones(3, 1)
        )[0]
    )
    gap = sy.factor(joint - marginal * marginal.subs(s, t))
    whole = sy.factor(joint.subs(t, s))
    weights = (1, 3, 2, 5, 4)

    def words(sequence):
        state = sy.Matrix([[half, half]]) * enter
        for value in sequence:
            state = state * embedded.subs(s, value)
        return sum(state)

    assert words(weights) == words(reversed(weights))
    frequency = sum(pi[i] * q[i, j] for i in range(3) for j in range(3, 6))
    witness = 2 * gap.subs({s: 1, t: 1})
    return {
        "generator": str(q),
        "pi": str(pi.T),
        "type_transition": str(persistent),
        "type_entrance": str(enter),
        "conditional_laplace": [str(sy.factor(x)) for x in dwell],
        "marginal": str(marginal),
        "joint_gap": str(gap),
        "gap_at_1": str(gap.subs({s: 1, t: 1})),
        "covariance": str(gap.diff(s, t).subs({s: 0, t: 0})),
        "cv2_whole": str(
            whole.diff(s, 2).subs(s, 0) / whole.diff(s).subs(s, 0) ** 2 - 1
        ),
        "all_weights_n1": all_frequencies(whole, s, 1),
        "five_weight_word_both_directions": str(words(weights)),
        "entropy_rate_kB": float(entropy),
        "event_rate": str(frequency),
        "witness": str(witness),
        "entropy_per_cycle_lower": float(4 * (witness / (1 + 2 / sy.E)) ** 2),
        "entropy_per_cycle_true": float(entropy / frequency),
        "entropy_exact": str(entropy),
    }


def joint_spectra():
    s, t = sy.symbols("s t")
    w = sy.Matrix([[2, 1], [1, 4]]) / 8
    p = w * sy.ones(2, 1)
    b = w.T * sy.ones(2, 1)
    rate_a, rate_b = sy.Matrix([1, 3]), sy.Matrix([2, 4])
    ma, mb = (
        p.multiply_elementwise(rate_a.applyfunc(lambda v: 1 / v)),
        b.multiply_elementwise(rate_b.applyfunc(lambda v: 1 / v)),
    )
    ab = sy.diag(*[1 / v for v in ma]) * w
    ba = sy.diag(*[1 / v for v in mb]) * w.T
    forward = (s * sy.eye(2) + sy.diag(*rate_a)).inv() * ab
    back = (t * sy.eye(2) + sy.diag(*rate_b)).inv() * ba
    reference = (
        rate_a.applyfunc(lambda v: v / (v + s)).T
        * w
        * rate_b.applyfunc(lambda v: v / (v + t))
    )[0]
    assert sy.factor((p.T * forward * back * sy.ones(2, 1))[0] - reference) == 0
    # Known reversible four-state example: A has no internal jumps, B has conductance 3.
    lb = sy.Matrix([[2, sy.Rational(-3, 2)], [-3, 4]])
    mu = sorted(lb.eigenvals(), key=float)
    exits = lb * sy.ones(2, 1)
    slow = exits.applyfunc(lambda q: sy.simplify((mu[1] - q) / (mu[1] - mu[0])))
    signed = slow.row_join(sy.ones(2, 1) - slow) / 2
    kernel = (t * sy.eye(2) + lb).inv() * exits
    spectral = signed * sy.Matrix([v / (t + v) for v in mu])
    assert (spectral - kernel / 2).applyfunc(sy.simplify) == sy.zeros(2, 1)
    assert min(map(float, signed)) < 0
    return {
        "witness_table": str(w),
        "rates_A": list(map(str, rate_a)),
        "rates_B": list(map(str, rate_b)),
        "masses": list(map(str, list(ma) + list(mb))),
        "joint": str(sy.factor(reference)),
        "reversible_signed_table": str(signed),
        "signed_rates_B": list(map(str, mu)),
        "least_coefficient": min(map(float, signed)),
    }


def entropy_check(operator, a, b, weight, discrete):
    n = len(operator)
    balance = operator.T - np.eye(n) * int(discrete)
    balance[-1] = 1
    stationary = np.linalg.solve(balance, np.eye(n)[-1])
    flux = stationary[:, None] * operator
    np.fill_diagonal(flux, 0)
    symmetric = (flux + flux.T) / 2
    observed = flux > 0
    contributions = np.zeros((n, n))
    contributions[observed] = flux[observed] * np.log(
        flux[observed] / symmetric[observed]
    )
    kl_rate = contributions.sum()
    entropy = np.sum(flux[observed] * np.log(flux[observed] / flux.T[observed]))
    incoming = flux[np.ix_(b, a)].sum(axis=0)
    event_rate = incoming.sum()
    nu = incoming / event_rate
    ref = symmetric[np.ix_(b, a)].sum(axis=0) / event_rate
    initial_kl = np.sum(nu * np.log(nu / ref))
    phase = operator.copy()
    phase[np.ix_(b, a)] = 0
    indices = np.eye(n) * int(discrete)
    start = np.zeros(n)
    start[a] = nu
    occupation = np.linalg.solve((indices - phase).T, start)
    cycle_kl = initial_kl + occupation @ (contributions.sum(axis=1) / stationary)
    assert abs((cycle_kl - initial_kl) * event_rate - kl_rate) < 1e-11
    assert cycle_kl * event_rate <= entropy / 2 + 1e-11
    transformed = []
    kappas = []
    for source, target in ((a, b), (b, a)):
        block = (weight + int(discrete)) * np.eye(len(source)) - operator[
            np.ix_(source, source)
        ]
        hit = np.linalg.solve(block, operator[np.ix_(source, target)])
        transformed.append(hit)
        palm = flux[np.ix_(target, source)].sum(axis=0) / event_rate
        f = hit.sum(axis=1)
        kappas.append(palm @ (f - weight * np.linalg.solve(block, f)))
    joint = (nu @ transformed[0] @ transformed[1]).sum()
    witness = 2 * joint - sum(kappas)
    lower = 4 * (max(0, witness) / (1 + 2 / np.e)) ** 2
    assert lower <= entropy / event_rate + 1e-11
    return {
        "path_divergence": float(cycle_kl),
        "entropy_per_cycle": float(entropy / event_rate),
        "witness": float(witness),
        "lower": float(lower),
    }


def main():
    rng = np.random.default_rng(624279)
    rows = []
    for i in range(120):
        n = 4 + i % 7
        a = np.arange(n // 2)
        b = np.arange(n // 2, n)
        upper = np.triu(np.exp(rng.uniform(-2, 2, (n, n))), 1)
        w = upper + upper.T
        mass = np.exp(rng.uniform(-2, 2, n))
        q = (w - np.diag(w.sum(axis=1))) / mass[:, None]
        s, t = np.exp(rng.uniform(-2, 2, 2))
        for discrete in (False, True):
            physical = expm(q * 0.1) if discrete else q
            x, y = np.expm1(0.1 * np.array([s, t])) if discrete else (s, t)
            error, slack = check(physical, mass, a, b, x, y, discrete)
            eig = matrix_check(physical, mass, a, b, (x, 2 * x), discrete)
            rows.append(
                {
                    "discrete": discrete,
                    "max_solver_error": error,
                    "slack": slack,
                    "eigenvalue": eig,
                }
            )
    sharp = []
    for eps in (0.1, 0.01, 0.001, 0.99):
        flux = np.array([[1 - eps, eps], [eps, 1 - eps]])
        w = np.block([[np.zeros((2, 2)), flux], [flux.T, np.zeros((2, 2))]])
        m = np.array([1, 1 / 3, 1, 1 / 3])
        q = (w - np.diag(w.sum(axis=1))) / m[:, None]
        a, b = np.arange(2), np.arange(2, 4)
        ka, _, nu, ga, va = interval_kernel(q, m, a, b, 1, False)
        kb, _, _, gb, vb = interval_kernel(q, m, b, a, 1, False)
        ratio = ((nu @ ka @ kb).sum() - ga * gb) / np.sqrt(va * vb)
        assert abs(ratio - (1 - 2 * eps)) < 1e-12
        sharp.append({"off_diagonal_flux_fraction": eps, "ratio": float(ratio)})
    entropy_rows = []
    for iteration in range(48):
        n = 4 + iteration % 5
        a, b = np.arange(n // 2), np.arange(n // 2, n)
        rates = np.exp(rng.uniform(-2, 2, (n, n)))
        np.fill_diagonal(rates, 0)
        q = rates - np.diag(rates.sum(axis=1))
        entropy_rows.append(entropy_check(q, a, b, 1, False))
        entropy_rows.append(entropy_check(expm(q * 0.15), a, b, np.expm1(0.15), True))
    result = {
        "independent_solver_count": len(rows),
        "max_abs_discrepancy": max(row["max_solver_error"] for row in rows),
        "least_slack": min(row["slack"] for row in rows),
        "least_block_eigenvalue": min(row["eigenvalue"] for row in rows),
        "sharp_family": sharp,
        "driven": driven(),
        "joint_spectra": joint_spectra(),
        "time_reversible_observation": reversible_observation(),
        "entropy_checks": {
            "count": len(entropy_rows),
            "max_ratio_of_cycle_KL_to_entropy": max(
                row["path_divergence"] / row["entropy_per_cycle"]
                for row in entropy_rows
            ),
        },
    }
    (RUN / "checks.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    main()
