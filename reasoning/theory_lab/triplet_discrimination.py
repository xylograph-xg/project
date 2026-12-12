"""Stress-test the TMCz-BO intervals and compare two triplet preparations."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import math
from itertools import product

import numpy as np
from scipy.linalg import expm

from theory_lab.triplet_rates import RUN, rate_interval


def shifted(row, fast, slow, odds, yield_scale):
    """Scale the slow/fast amplitude ratio with the fast amplitude fixed."""
    return dict(row, k_p_s=row["k_p_s"] * fast, k_d_s=row["k_d_s"] * slow,
                A_d=row["A_d"] * odds, PLQY_percent=row["PLQY_percent"] * yield_scale)


def limiting_pair(cold, warm, radius):
    """Exact interval endpoints attaining the smallest cold/warm ratio in the box."""
    low, high = 1-radius, 1+radius
    for row in (cold, warm):
        assert row["k_p_s"] * low > row["k_d_s"] * high
        assert row["A_d"] * high < row["A_p"]
    candidates = [rate_interval(shifted(cold, low, slow, low, low))[0]
                  for slow in (low, high)]
    warm_upper = rate_interval(shifted(warm, high, high, high, low))[1]
    return min(candidates), warm_upper


def compare(cold, warm):
    baseline = rate_interval(cold)[0] / rate_interval(warm)[1]
    fp = cold["A_p"] / (cold["A_p"] + cold["A_d"])
    fd = 1-fp
    p, d = cold["k_p_s"], cold["k_d_s"]
    a = fp*p + fd*d
    c = fp*fd*(p-d)**2
    critical_yield = (fp/p + fd/d) * (a - c/rate_interval(warm)[1])
    # Negative critical yields put equality outside the physical domain.
    if 0 < critical_yield <= 1:
        at_equality = dict(cold, PLQY_percent=100*critical_yield)
        assert math.isclose(rate_interval(at_equality)[0], rate_interval(warm)[1])

    left, right = 0.0, 0.4
    if baseline <= 1:
        right = 0
    else:
        worst_cold, worst_warm = limiting_pair(cold, warm, right)
        assert worst_cold <= worst_warm
        for _ in range(40):
            middle = (left + right)/2
            worst_cold, worst_warm = limiting_pair(cold, warm, middle)
            if worst_cold > worst_warm:
                left = middle
            else:
                right = middle
    cold_at_limit, warm_at_limit = limiting_pair(cold, warm, right)
    if baseline > 1:
        assert math.isclose(cold_at_limit, warm_at_limit, rel_tol=1e-10)
    c5, w5 = limiting_pair(cold, warm, 0.05)
    ns_cold = dict(cold, k_p_s=cold["k_p_ns_fit_s"])
    ns_warm = dict(warm, k_p_s=warm["k_p_ns_fit_s"])
    return dict(cold_K=cold["T_K"], warm_K=warm["T_K"], minimum_ratio=baseline,
                critical_cold_PLQY_percent=critical_yield*100,
                critical_joint_relative_error_percent=100*right,
                limiting_rates_per_second=[cold_at_limit, warm_at_limit],
                minimum_ratio_at_5_percent=c5/w5,
                minimum_ratio_with_ns_fast_rate=rate_interval(ns_cold)[0]/rate_interval(ns_warm)[1])


def check_box(cold, warm):
    """Compare the analytic extremes with direct evaluations, including interior slow rates."""
    radius = 0.05
    lower, upper = limiting_pair(cold, warm, radius)
    low, high = 1-radius, 1+radius
    for row, endpoint in ((cold, 0), (warm, 1)):
        values = []
        for fast, slow, odds, scale in product((low, 1, high), np.linspace(low, high, 9),
                                              (low, 1, high), (low, 1)):
            values.append(rate_interval(shifted(row, fast, slow, odds, scale))[endpoint])
        observed, expected = (min(values), lower) if endpoint==0 else (max(values), upper)
        assert math.isclose(observed, expected, rel_tol=1e-12)


def hidden_exchange(row):
    """Split one triplet into two while keeping the PL from a singlet pulse exactly fixed."""
    lower, b = rate_interval(row)
    r = (lower + b)/2
    f = r/b
    v = row["A_d"] / (row["A_p"] + row["A_d"])
    p, d = row["k_p_s"], row["k_d_s"]
    a = (1-v)*p + v*d
    isc = v*(1-v)*(p-d)**2/r
    kr = row["PLQY_percent"]/100 / ((1-v)/p + v/d)
    assert a >= kr + isc - 1e-6 and 0 < f < 1
    times = np.geomspace(1e-10, 15/d, 60)
    expected = (1-v)*np.exp(-p*times) + v*np.exp(-d*times)
    errors = []
    for exchange in (1e6, 1e9):
        matrix = np.array([[-a, b, 0.],
                           [f*isc, -b-(1-f)*exchange, f*exchange],
                           [(1-f)*isc, (1-f)*exchange, -b-f*exchange]])
        signal = np.array([expm(matrix*t)[0,0] for t in times])
        q = np.linalg.solve(-matrix, [1., 0., 0.])[0]*kr
        assert math.isclose(q, row["PLQY_percent"]/100, rel_tol=1e-11)
        errors.append(float(np.max(np.abs(signal-expected))))
    assert max(errors) < 1e-11
    return dict(active_fraction=f, max_normalized_PL_error=errors, exchange_per_second=[1e6,1e9])


def paired_gates(direct_return):
    """Propagate S,L,C populations, their weighted fluorescence integrals, and a common detector.

    Time unit is microseconds. The L and C columns are separate pulse preparations.
    """
    u, loss = 8.0, 2.0
    # S exits at 30 (fluorescence 10, ISC into L 12 and C 3, other loss 5).
    # L exits at 7 (return 3, exchange to C 3, other loss 1).
    generator = np.array([[-30., 3., direct_return], [12., -7., u],
                          [3., 3., -(u+loss+direct_return)]])
    augmented = np.zeros((4, 4))
    augmented[:3,:3] = generator
    augmented[3,0] = 10.   # emitted photon flux drives a common 20 ns response
    augmented[3,3] = -50.
    gates = {}
    for gate in (0., 10., 20.):
        # Exponential weighting is equivalent to subtracting sI from the generator.
        integral = np.zeros((5, 5))
        integral[:4,:4] = augmented - gate*np.eye(4)
        integral[4,3] = 50.
        early = expm(20*integral)[4,1:3]
        complete = expm(40*integral)[4,1:3]
        assert np.allclose(early, complete, atol=1e-12, rtol=1e-10)
        gates[gate] = complete.tolist()
    area_ratio = gates[0.][1] / gates[0.][0]
    def scaled_ratio(gate):
        lum_l, lum_c = gates[gate]
        return (lum_c/lum_l)/area_ratio
    first, second = scaled_ratio(10.), scaled_ratio(20.)
    prediction = first / (2-first)
    result = dict(photon_integrals_L_C=gates, area_ratio=area_ratio, Z1=first, Z2=second,
                  predicted_Z2=prediction)
    if 0 < first < 1 and 0 < area_ratio <= 1:
        h = 10 * first/(1-first)
        result.update(inferred_u_per_us=h*area_ratio, inferred_loss_per_us=h*(1-area_ratio))
    return result


def preparation_counterexample():
    """A waiting state inside the molecule or a delayed external input yields the same PL."""
    downstream = np.array([[-30., 3.], [15., -7.]])  # S,L only
    internal = np.array([[-30., 3., 0.], [15., -7., 8.], [0., 0., -10.]])
    delta_l = np.array([0., 1.])
    # External injection into L is 8 exp(-10 t) per incident excitation.
    # Integrating its convolution with exp(Bt) gives this difference of exponentials.
    max_difference = 0.
    for t in np.geomspace(1e-4, 8., 80):
        initial_c = expm(t*internal)[0,2]
        response = (expm(t*downstream) - math.exp(-10*t)*np.eye(2)) @ delta_l
        external = 8*np.linalg.solve(downstream + 10*np.eye(2), response)
        max_difference = max(max_difference, abs(10*(initial_c - external[0])))
    assert max_difference < 1e-12
    return float(max_difference)


def main():
    rows = json.loads((RUN / "observations.json").read_bytes())["rows"]
    solvents = sorted({row["solvent"] for row in rows})
    results = {}
    for solvent in solvents:
        series = sorted((row for row in rows if row["solvent"]==solvent), key=lambda row:row["T_K"])
        assert [row["T_K"] for row in series] == list(range(250,301,10))
        check_box(series[0], series[-1])
        results[solvent] = dict(endpoints=compare(series[0],series[-1]),
                                adjacent=[compare(c,w) for c,w in zip(series,series[1:])],
                                singlet_preparation_300K=hidden_exchange(series[-1]))
    serial = paired_gates(0.)
    bypass = paired_gates(3.)
    assert math.isclose(serial["inferred_u_per_us"], 8.) and math.isclose(serial["inferred_loss_per_us"], 2.)
    assert math.isclose(serial["Z2"], serial["predicted_Z2"])
    assert abs(bypass["Z2"]-bypass["predicted_Z2"]) > 0.01
    print(json.dumps(dict(solvents=results, serial_triplet=serial, direct_bypass=bypass,
                          external_delay_max_flux_difference_per_us=preparation_counterexample()), indent=2))


if __name__ == "__main__":
    main()
