"""Propagate a pair of observationally equivalent early histories into a new spectral channel."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.integrate import quad, solve_ivp

from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_step_flux import write_receipt
from theory_lab.npb_subband import photon_plan


def calculate():
    source = json.loads((OUT / 'early-analytic-pair.json').read_text())
    pair = source['pair']
    rates = np.array(source['rates_per_ms'])
    amplitude = pair['df_amplitude_at_1ms']
    loss, conversion, leak = (pair[key] for key in ('k_per_ms', 'c', 'leak'))

    def df(time):
        return amplitude * np.mean(np.exp(-rates * (time - 1.0)))

    def hazard(time):
        weights = np.exp(-rates * (time - 1.0))
        return (weights @ rates) / weights.sum()

    def derivative(time, state):
        variable = conversion + leak * (hazard(time) - loss)
        return -loss * state - df(time) * np.array([conversion, variable])

    terminal = source['terminal_ms']
    pure = pair['terminal_PH']
    solution = solve_ivp(derivative, (terminal, 0.94), [pure, pure + leak * df(terminal)],
                         method='DOP853', rtol=1e-12, atol=1e-14, dense_output=True)
    if not solution.success:
        raise RuntimeError(solution.message)
    raw = load_series(85)
    records = sorted((time, name, val) for name, series in zip(('PH', 'DF'), raw)
                     for time, val in series if 1 <= time <= 2)
    rows = []
    first = []
    for convention, start, stop in [('opening', 1.0, 1.1), ('centered', 0.95, 1.05)]:
        stored = next(x for x in pair['shared_gate_readings'] if x['label'] == convention)
        for index, (time, channel, measured) in enumerate(records):
            a, b = start * time, stop * time

            def mean(fn):
                return quad(fn, a, b, epsabs=1e-12)[0] / (b - a)

            fluorescence = mean(df)
            ph = mean(lambda t: solution.sol(t)[0])
            alternate = mean(lambda t: solution.sol(t)[1])
            total = ph + leak * fluorescence
            shared = total if channel == 'PH' else fluorescence
            assert abs(total - alternate) < 1e-9
            assert np.isclose(shared, stored['predicted'][index], atol=1e-9, rtol=0)
            assert np.isclose(measured, stored['observed'][index])
            row = dict(label=convention, channel=channel, nominal_ms=time, edges_ms=[a, b],
                       observed=measured, shared=shared, pure_PH_with_leak=ph,
                       first_model_DF_fraction_in_PH=leak * fluorescence / total)
            rows.append(row)
        first.append(next(x for x in rows if x['channel'] == 'PH' and x['label'] == convention))
    w = min(x['first_model_DF_fraction_in_PH'] for x in first)
    gmin, gmax, relative_df = 0.48, 0.52, 0.20
    pmax = gmax * (1 - w * (1 - relative_df))
    return dict(first_gate_rows=first, all_early_rows=rows, reference_g=[gmin, gmax],
                h_over_g_upper=relative_df, first_gate_w_floor_for_this_pair=w,
                leak_model_p_upper=pmax, pure_model_p_lower=gmin,
                absolute_half_gap=(gmin - pmax) / 2, count_design=photon_plan(pmax, gmin))


if __name__ == '__main__':
    write_receipt(OUT / 'early-pair-subband.json', calculate())
