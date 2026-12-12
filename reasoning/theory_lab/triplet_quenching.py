"""Finite scale ambiguity in the OQAO S--early--late chain. Rates are in inverse microseconds."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from itertools import product
from research_paths import RESEARCH

import numpy as np
from scipy.linalg import expm

from theory_lab.triplet_identifiability import integrated_signal, triplet_rates


ROOT = RESEARCH
PREVIOUS = ROOT / 'triplet-identifiability'
RUN = ROOT / 'triplet-quenching'


def chain(r, u, v, le, ll, isc, radiative):
    return np.array([[-isc-radiative, r, 0.],
                     [isc, -(r+u+le), v],
                     [0., u, -(v+ll)]])


def emission(matrix, radiative):
    return np.linalg.solve(-matrix.T, [radiative,0.,0.])


def summarize(matrix, radiative):
    photons = emission(matrix, radiative)
    r, _, u, v, le, ll = triplet_rates(matrix[0,1:],matrix[1:,1:])
    no_conversion = matrix.copy()
    no_conversion[2,1] = 0.
    no_conversion[1,1] += u
    off = emission(no_conversion, radiative)[1]
    return dict(exchange_early_late=u, exchange_late_early=v, early_loss=le, late_loss=ll,
                equilibrium_rate_ratio=u/v, pure_photons=photons.tolist(), late_early=photons[2]/photons[1],
                mixed_25S_75early=.25*photons[0]+.75*photons[1],
                mixed_25S_75late=.25*photons[0]+.75*photons[2],
                off_pure_early=off, off_relative_gain=off/photons[1]-1)


def bounds_for_late(tau):
    _, forward, back, early_loss, late_loss = tau
    return (early_loss/(early_loss+forward)) * (late_loss/(late_loss+back))


def time_integral(matrix, terminal):
    initial = np.array([1.,0.,0.])
    last = expm(matrix*terminal) @ initial
    return np.linalg.solve(matrix, last-initial)


def calibrated_window(matrix, spectral_ratio):
    """Test finite windows with an independently known late/early readout gain."""
    endpoints = [0.08, 1., 12., 120.]
    initial_s = np.array([1., 0., 0.])
    rows, deltas = [], []
    for a, b in zip(endpoints, endpoints[1:]):
        area = time_integral(matrix, b)-time_integral(matrix, a)
        change = (expm(matrix*b)-expm(matrix*a)) @ initial_s
        rows.append([area[1], -spectral_ratio*area[2]])
        deltas.append(spectral_ratio*change[2])
    design = np.array(rows)
    h, late_exit = np.linalg.solve(design[:2], deltas[:2])
    assert np.allclose([h/spectral_ratio, late_exit], [matrix[2,1], -matrix[2,2]])
    heldout = abs(design[2] @ [h, late_exit]-deltas[2])
    assert heldout < 1e-9
    return dict(relative_readout_gain=spectral_ratio, estimated_forward=h/spectral_ratio,
                estimated_late_exit=late_exit, holdout_balance_error=heldout)


def oxygen_product(matrix, q, detection_gain=2.3):
    """Idealized formation signal, assuming equal known product yields, no singlet contribution."""
    z = np.array([0.1, 0.3, 1.0])
    response, product_yields = [], []
    for level in z:
        population_area = np.linalg.solve(-matrix + np.diag(level*q), [1.,0.,0.])
        observed = detection_gain*level*(q[1:] @ population_area[1:])
        response.append(observed/(level*population_area[1]))
        product_yields.append(observed/detection_gain)
    C = -matrix[2,2]
    shape = q[2]/(C+z*q[2])
    design = np.column_stack((np.ones(3),shape))
    A,B = np.linalg.solve(design[[0,2]], np.array(response)[[0,2]])
    u = q[1]*B/A
    assert np.isclose(matrix[2,1],u)
    assert np.isclose(design[1] @ [A,B],response[1])
    return dict(normalized_pair_ratio=response[0]/response[2],
                product_per_initial_S=product_yields, recovered_u=u)


def study(fit, metadata):
    times_unc = np.array(fit['tau_and_reported_half_width_us'])
    r, u, v, le, ll = 1/times_unc[:,0]
    isc, radiative = 1000/np.array(metadata['tau_ISC_rad_ns'])
    base = chain(r,u,v,le,ll,isc,radiative)
    be, bl = -base.diagonal()[1:]
    scale_lo, scale_hi = v/bl, (be-r)/u
    time = np.geomspace(.0001,700.,65)
    quench = np.array(metadata['oxygen_extra_rates_per_us'])
    max_trace_difference, max_yield_difference, max_mixed_input_difference = 0.,0.,0.
    summaries = {}
    for label, d in [('lower',scale_lo),('published',1.),('upper',scale_hi)]:
        # At either endpoint one loss vanishes algebraically.
        early = 0. if label == "upper" else be-r-d*u
        late = 0. if label == "lower" else bl-v/d
        if not (early >= 0 and late >= 0 and r > 0 and d*u > 0 and v/d > 0):
            raise ValueError("negative or invalid physical rate")
        matrix = chain(r,d*u,v/d,early,late,isc,radiative)
        scale = np.diag([1.,1.,d])
        assert np.allclose(matrix, scale @ base @ np.linalg.inv(scale))
        summaries[label] = summarize(matrix,radiative)
        summaries[label]['oxygen_product'] = oxygen_product(matrix,quench)
        for z in (0., .37, 1.):
            original, alternative = (k-np.diag(z*quench) for k in (base,matrix))
            arrays = [np.array([expm(k*t)[:,0] for t in time]) for k in (original,alternative)]
            obs = [a / a.max(axis=0) for a in arrays]
            error = max(np.max(abs(obs[1]-obs[0])), np.max(abs(arrays[0][:,0]-arrays[1][:,0])))
            max_trace_difference = max(max_trace_difference, error)
            max_yield_difference = max(max_yield_difference, abs(emission(original,radiative)[0] -
                                                                 emission(alternative,radiative)[0]),
                                       radiative*abs(time_integral(original,9.)[0] -
                                                     time_integral(alternative,9.)[0]))
        # Held out: time-dependent loss applied AFTER the first segment, same pure S pulse.
        scheduled = [expm((k-np.diag(quench))*.7) @ expm(k*1.2)[:,0] for k in (base,matrix)]
        max_mixed_input_difference = max(max_mixed_input_difference,
                                         np.max(abs(scheduled[1]-scale@scheduled[0])))
    assert max(max_trace_difference,max_yield_difference,max_mixed_input_difference) < 5e-10
    assert np.isclose(summaries['lower']['late_early'],1.)
    assert np.isclose(summaries['upper']['late_early'],bounds_for_late(times_unc[:,0]))
    assert abs(summaries['lower']['off_relative_gain']) < 1e-11
    assert np.isclose(summaries['upper']['off_pure_early'],1.)  # published zero S nonradiative loss
    # Independent integration; the bounded integral Eq. S11 is also invariant.
    areas, error_estimate = integrated_signal(lambda t: radiative*expm(base*t)[0], tolerance=1e-10)
    assert np.allclose(areas, summaries['published']['pure_photons'],rtol=1e-8,atol=1e-9)
    # Check the transfer-function continued fraction, including additional differential losses.
    for s in (.002,.1,1.,15.):
        for z in (0.,.37,1.):
            a0, e0, l0 = -base.diagonal() + z*quench
            cf = 1/(s+a0-isc*r/(s+e0-u*v/(s+l0)))
            exact = np.linalg.solve(s*np.eye(3)-base+np.diag(z*quench),[1.,0.,0.])[0]
            assert np.isclose(cf,exact,rtol=1e-12)
    corners = [bounds_for_late(times_unc[:,0]+signs*times_unc[:,1])
               for signs in product((-1,1),repeat=5)]
    precision_loss = 1-scale_lo
    # Free energies include state degeneracy. This interpretation is conditional
    # on the two elementary exchange rates obeying local detailed balance.
    kbT_meV = 8.617333262e-2 * 298.
    gap_limits = [kbT_meV*np.log(summaries[label]['equilibrium_rate_ratio']) for label in ('lower','upper')]
    for row in summaries.values():
        ratio = row['equilibrium_rate_ratio']
        assert np.isclose(np.sqrt(u*v*ratio),row['exchange_early_late'])
    pair_lo, pair_hi = [summaries[label]['oxygen_product']['normalized_pair_ratio']
                        for label in ('lower','upper')]
    assert pair_lo < pair_hi
    return dict(quadrature_error_estimate=error_estimate, scale_limits=[scale_lo,scale_hi], b_early=be,b_late=bl,
                relative_pair_precision_to_separate_endpoints=(pair_hi-pair_lo)/(pair_hi+pair_lo),
                exchange_product=u*v,variants=summaries,
                return_floor_over_marginal_box=[min(corners),max(corners)],
                max_fractional_scale_error_to_exclude_lossless_late=precision_loss,
                conditional_Fearly_minus_Flate_meV=gap_limits,
                calibrated_window=calibrated_window(base, 1.7),
                energy_half_width_for_factor_1p1_meV=2*kbT_meV*np.log(1.1),
                fixed_early_tolerance=fit['collinearity_radii'][0],
                fastest_late_ratio_range=[fit['ratios'][-1][1]/scale_hi,fit['ratios'][-1][1]/scale_lo],
                max_optical_trace_difference=max_trace_difference,
                max_yield_difference=max_yield_difference,max_switched_condition_error=max_mixed_input_difference)


if __name__ == '__main__':
    source = json.loads((PREVIOUS/'oqao.json').read_bytes())['solvent']
    meta = json.loads((RUN/'oxygen-input.json').read_bytes())['solvents']
    assert source.keys()==meta.keys()
    print(json.dumps({s:study(fit,meta[s]) for s,fit in source.items()},indent=2, allow_nan=False))
