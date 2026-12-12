"""Conditional identifiability of S ↔ (T1,T2) using calibrated fluorescence preparations.

Time in microseconds, rates in inverse microseconds. All examples are synthetic.
Prints the complete reproduction record to stdout.
"""
if not __debug__:
    raise RuntimeError("Scientific checks require Python without -O or -OO")

import json
from itertools import product

import numpy as np
from scipy.integrate import quad_vec
from scipy.linalg import expm
from scipy.optimize import linprog


GATES = np.array([0., 1., 5.])
NAMES = ("return_1", "return_2", "exchange_12", "exchange_21", "loss_1", "loss_2")
BASE = [2., 0.4, 0.8, 1.3, 0.3, 0.7]


def generator(rates):
    r1, r2, u, v, l1, l2 = rates
    # S emits at 1, loses at 0.3 and feeds T1,T2 at 0.7,0.45.
    return np.array([[-2.45, r1, r2],
                     [0.7, -(r1 + l1 + u), v],
                     [0.45, u, -(r2 + l2 + v)]])


def triplet_rates(row, block):
    u, v = block[1, 0], block[0, 1]
    loss = -block.diagonal() - row - np.array([u, v])
    return np.array([*row, u, v, *loss])


def emission_ratios(matrix, gates):
    values = []
    for s in gates:
        areas = np.linalg.solve((s * np.eye(3) - matrix).T, [1., 0., 0.])
        values.append(areas[1:] / areas[0])
    return np.array(values)


def recover(gates, ratios):
    difference = ratios[1:] - ratios[0]
    weighted = gates[:, None] * ratios
    block = np.linalg.solve(difference, weighted[1:] - weighted[0])
    row = ratios[0] @ (gates[0] * np.eye(2) - block)
    return triplet_rates(row, block)


def physical_counterexample(matrix):
    transform = np.array([[1., 0., 0.], [0., 0.92, 0.10], [0., 0.08, 0.90]])
    inverse = np.linalg.inv(transform)
    other = transform @ matrix @ inverse
    rates = triplet_rates(other[0, 1:], other[1:, 1:])
    assert rates.min() > 0 and np.all(other[1:, 0] > 0)
    # PL plus three unknown TA response rows. Their absolute scales can be finite and positive here.
    spectra = np.array([[1., 0., 0.], [0.45, 0.25, 0.75],
                        [0.2, 0.8, 0.5], [0.7, 0.6, 0.35]])
    other_spectra = spectra @ inverse
    assert other_spectra.min() >= 0
    times = np.linspace(0., 8., 81)
    reference = np.array([spectra @ expm(matrix*t) for t in times])
    comparison = np.array([other_spectra @ expm(other*t) for t in times])
    pl_ta_deviation = np.max(np.abs(reference[:, :, 0] - comparison[:, :, 0]))
    pure_t1_pl_deviation = np.max(np.abs(reference[:, 0, 1] - comparison[:, 0, 1]))
    assert pl_ta_deviation < 1e-12 and pure_t1_pl_deviation > 0.01
    return dict(alternative_rates=rates.tolist(), transform=transform.tolist(),
                alternative_ISC=other[1:, 0].tolist(), response=spectra.tolist(),
                alternative_response=other_spectra.tolist(), S_prep_max_error=pl_ta_deviation,
                T1_prep_max_PL_difference=pure_t1_pl_deviation)


def calibrated_spectra(matrix):
    # Calibrated PL, a total triplet population channel and a calibrated contrast.
    response = np.array([[1., 0., 0.], [0., 1., 1.], [0., 0.25, 0.8]])
    initial = np.array([1., 0., 0.])
    states = np.column_stack([np.linalg.solve(s*np.eye(3)-matrix, initial) for s in GATES])
    measured = response @ states
    inferred = np.linalg.solve(response, measured)
    fitted = np.linalg.solve(inferred.T, (GATES * inferred - initial[:, None]).T).T
    assert np.allclose(fitted, matrix)
    return dict(response_rank=int(np.linalg.matrix_rank(response)),
                state_integral_rank=int(np.linalg.matrix_rank(states)),
                state_integral_condition=np.linalg.cond(states),
                max_rate_error=np.max(np.abs(fitted-matrix)))


def degeneracy():
    # Distinct return rates with the same rM = -2r keep every PL preparation equivalent.
    first = [1.2, 0.8, 0.3, 0.4, 0.7, 1.4]
    second = [1.2, 0.8, 1.5, 2.4, 0.3, 2.4]
    matrices = [generator(rates) for rates in (first, second)]
    for matrix in matrices:
        assert np.allclose(matrix[0, 1:] @ matrix[1:, 1:], -2*matrix[0, 1:])
    times = np.linspace(0., 8., 81)
    deviation = max(np.max(abs((expm(matrices[0]*t)-expm(matrices[1]*t))[0])) for t in times)
    assert deviation < 1e-12
    return dict(rates=[first, second], PL_all_three_initial_states_max_difference=deviation)


def parameter_bounds(gates, ratios, radius):
    """Necessary linear constraints for interval-valued ratios, column by column.

    In each column (s+b_i)*g_i - outgoing_exchange*g_j = r_i.
    Allowing the columns to use independent ratio errors gives conservative outer limits.
    """
    lower, upper = ratios*(1-radius), ratios*(1+radius)
    bounds = {}
    for i in range(2):
        j = 1-i
        # Unknowns: direct return r, total triplet exit b, exchange to the other triplet k.
        lhs = [[1., -1., 1.]]
        rhs = [0.]  # loss = b-k-r >= 0
        for n, s in enumerate(gates):
            lhs.extend([[-1., lower[n,i], -upper[n,j]], [1., -upper[n,i], lower[n,j]]])
            rhs.extend([-s*lower[n,i], s*upper[n,i]])
        for name, vector in [(NAMES[i],[1,0,0]), (NAMES[2+i],[0,0,1]), (NAMES[4+i],[-1,1,-1])]:
            endpoints = []
            for sign in (1,-1):
                fit = linprog(sign*np.array(vector), A_ub=lhs, b_ub=rhs, bounds=(0,None))
                if fit.status == 3 and sign == -1:
                    endpoints.append(None)
                elif fit.success:
                    endpoints.append(float(sign*fit.fun))
                else:
                    raise ValueError(fit.message)
            bounds[name] = endpoints
    return bounds


def compatible_examples(ratios, radius):
    """Construct physical witnesses inside the reported ratio error box."""
    fits = []
    for signs in product((-1, 1) if radius else (0,), repeat=6):
        trial = ratios * (1 + radius*np.reshape(signs, ratios.shape))
        estimated = recover(GATES, trial)
        if min(estimated) >= 0:
            discrepancy = np.max(abs(emission_ratios(generator(estimated), GATES)/ratios-1))
            assert discrepancy <= radius + 1e-10
            fits.append(estimated)
    fits.append(np.array(BASE))
    low = min(fits, key=lambda v: v[2])
    high = max(fits, key=lambda v: v[2])
    return dict(physical_corners=len(fits)-1, low_exchange_witness=low.tolist(),
                high_exchange_witness=high.tolist())


def curvature(gates, ratios):
    slopes = np.diff(1/ratios, axis=0) / np.diff(gates)[:, None]
    return (slopes[1] - slopes[0]) / (gates[2]-gates[0])


def curvature_check():
    # Distinct gates, distinct rates, a zero direct return, a missing exchange,
    # and a common triplet return mode; all must satisfy the same identity.
    test_sets = [BASE, [0., 0.8, 1.1, 0.4, 0.7, 1.4], [1.2, 0.8, 0., 0.4, 0.7, 1.4],
                 [1.2, 0.8, 0.3, 0.4, 0.7, 1.4]]
    rng = np.random.default_rng(146)
    test_sets.extend(rng.uniform(0.1, 3., size=(50, 6)))
    errors = []
    for rates in test_sets:
        matrix = generator(rates)
        block, row = matrix[1:, 1:], matrix[0, 1:]
        obs = np.linalg.det(np.vstack((row, row @ block)))
        u, v = rates[2:4]
        gates = np.sort(rng.uniform(0., 6., size=3))
        ratios = emission_ratios(matrix, gates)
        numerators = np.array([np.linalg.det(s*np.eye(2)-block) for s in gates])[:, None] * ratios
        expected = np.array([-u, v])*obs/np.prod(numerators, axis=0)
        errors.append(float(max(abs(curvature(gates, ratios)-expected))))
    assert max(errors) < 1e-9
    return dict(cases=len(errors), max_absolute_difference=max(errors))


def zero_exchange_witness(ratios):
    # Under u=0 the reciprocal of g1 is a line. At the error threshold its
    # endpoint interpolation just touches the allowed central reciprocal.
    a, b, c = GATES
    fraction = (c-b)/(c-a)
    q = 1/ratios
    interpolated = fraction*q[0] + (1-fraction)*q[2]
    radii = abs(q[1]-interpolated)/(q[1]+interpolated)
    direction = np.sign(q[1, 0]-interpolated[0])
    endpoints = q[[0, 2], 0]/(1-direction*radii[0])
    slope = (endpoints[1]-endpoints[0])/(c-a)
    r1 = 1/slope
    b1 = (endpoints[0]-a*slope)*r1
    g1, g2 = r1/(GATES+b1), ratios[:, 1]
    design = np.column_stack((np.ones(3), g1, -g2))
    r2, v, b2 = np.linalg.solve(design, GATES*g2)
    rates = [r1, r2, 0., v, b1-r1, b2-r2-v]
    assert min(rates) >= 0
    errors = emission_ratios(generator(rates), GATES)/ratios-1
    assert np.isclose(np.abs(errors).max(), radii[0]) and max(abs(errors[:, 1])) < 1e-12
    return dict(curvatures=curvature(GATES, ratios).tolist(), collinearity_radii=radii.tolist(),
                zero_12_rates=rates, relative_errors=errors.tolist(), identity_check=curvature_check())


def preparation_controls():
    free = emission_ratios(generator([2., .4, 0., 0., .3, .7]), GATES)
    mixed = free @ np.array([.8, .2])
    # Extra exponential injection delay (mean 1 us) affects just this preparation.
    delayed = free[:, 0] / (1 + GATES)
    values = curvature(GATES, np.column_stack((free[:, 0], mixed, delayed)))
    assert abs(values[0]) < 1e-12 and min(abs(values[1:])) > 1e-4
    return dict(no_exchange_curvatures=dict(pure=values[0], unrecognized_20pct_mix=values[1],
                                            uncorrected_injection_delay=values[2]))


def integrated_signal(func, *, tolerance):
    areas, error, info = quad_vec(func, 0., np.inf, points=[.001, .01, .05, 1., 10.],
                                  epsabs=tolerance, epsrel=0., full_output=True)
    if not info.success or not np.isfinite(error) or error > tolerance or not np.isfinite(areas).all():
        raise ArithmeticError(f"quadrature unresolved ({error}): {info.message}")
    return areas, error


def main():
    matrix = generator(BASE)
    ratios = emission_ratios(matrix, GATES)
    # Independent forward calculation: integrate full time-domain PL from all three pulses.
    numerical, errors = [], []
    for s in GATES:
        areas, error = integrated_signal(lambda t: np.exp(-s*t)*expm(matrix*t)[0], tolerance=1e-12)
        errors.append(error)
        numerical.append(areas[1:]/areas[0])
    recovered = recover(GATES, np.array(numerical))
    assert np.allclose(recovered, BASE, atol=1e-9, rtol=0)

    block, row = matrix[1:, 1:], matrix[0, 1:]
    det_obs = np.linalg.det(np.vstack((row, row @ block)))
    a, b, c = GATES
    predicted_det = ((a-b)*(a-c)*(b-c)*det_obs /
                     np.prod([np.linalg.det(s*np.eye(2)-block) for s in GATES]))
    differences = ratios[1:]-ratios[0]
    assert np.isclose(predicted_det, np.linalg.det(differences))
    mix = np.array([0.35, 0.65])
    test_gate = 2.
    predicted = emission_ratios(generator(recovered), [test_gate])[0] @ mix
    areas, error = integrated_signal(lambda t: np.exp(-test_gate*t)*expm(matrix*t)[0], tolerance=1e-12)
    errors.append(error)
    observed = (areas[1:] @ mix)/areas[0]
    assert abs(predicted-observed) < 1e-10

    stress = {}
    for radius in (0., 0.001, 0.01):
        intervals = parameter_bounds(GATES, ratios, radius)
        for name, value in zip(NAMES, BASE):
            lo, hi = intervals[name]
            assert lo <= value+1e-8 and (hi is None or hi >= value-1e-8)
            if radius == 0:
                assert abs(hi-lo) < 1e-8
        stress[radius] = dict(outer_bounds=intervals, **compatible_examples(ratios, radius))

    prep = {}
    for fraction in (1., 0.7, 0.55, 0.5):
        purity = np.array([[fraction, 1-fraction], [1-fraction, fraction]])
        measured = ratios @ purity
        rank = np.linalg.matrix_rank(purity)
        if rank == 2:
            demixed = np.linalg.solve(purity.T, measured.T).T
            assert np.allclose(recover(GATES, demixed), BASE)
        prep[fraction] = dict(rank=int(rank), difference_gain=(1/abs(2*fraction-1) if rank==2 else None))

    print(json.dumps(dict(units="inverse microsecond", names=NAMES, baseline=BASE, gate_rates=GATES.tolist(),
                          quadrature_error_estimates=errors, gate_ratios=ratios.tolist(), recovered=recovered.tolist(), det_observability=det_obs,
                          det_gate_differences=predicted_det, condition=np.linalg.cond(differences),
                          held_out=dict(gate=test_gate, mixture=mix.tolist(), predicted=predicted, integrated=observed),
                          unknown_spectra=physical_counterexample(matrix), calibrated_spectra=calibrated_spectra(matrix),
                          degeneracy=degeneracy(), stress=stress, preparations=prep,
                          curvature=zero_exchange_witness(ratios), controls=preparation_controls()),
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
