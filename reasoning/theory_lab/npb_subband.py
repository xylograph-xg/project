"""Profile-based design for one same-gate count inside the original PH band."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.stats import binom

from theory_lab.npb_photon_balance import OUT


def predictions(row, ph_retention=(.48, .52), relative_df_cap=.2):
    """Return bounds on subband/parent photon probability over both pure hypotheses."""
    low, high = ph_retention
    w = row['physical_fraction_lower']
    leak_max = high * (1 - (1-relative_df_cap)*w)
    return dict(start_ms=row['start_ms'], readout_tolerance=row['relative_tolerance'],
                leak_fraction_lower=w, relative_df_retention_upper=relative_df_cap,
                ph_retention_range=[low, high], pure_yield_subband_min=low,
                pure_leak_subband_max=leak_max,
                ideal_normalized_half_gap=(1-relative_df_cap)*w/2,
                raw_half_gap=(low-leak_max)/2)


def photon_plan(p_leak, p_yield, risk=.05):
    # Classify X <= cutoff as the leak candidate. The two tails are monotone in p.
    if p_leak >= p_yield:
        return None
    start = 1
    while True:
        sizes = np.arange(start, 2 * start)
        cuts = binom.ppf(1-risk, sizes, p_leak).astype(int)
        false_yield = binom.sf(cuts, sizes, p_leak)
        false_leak = binom.cdf(cuts, sizes, p_yield)
        ok = np.flatnonzero((false_leak <= risk) & (false_yield <= risk))
        if len(ok):
            i = ok[0]
            return dict(parent_signal_photons=int(sizes[i]), cutoff=int(cuts[i]),
                        max_false_leak=false_leak[i], max_false_yield=false_yield[i],
                        conditional_risk_limit=risk)
        start *= 2


def run():
    profile = json.loads((OUT/'spectral-leak.json').read_text())['profile']
    selected = [row for row in profile if row['T'] == 85
                and row['relative_tolerance'] in (.10, .15)]
    designs = [predictions(row) for row in selected]
    for design in designs:
        design['photon_plan'] = photon_plan(design['pure_leak_subband_max'],
                                           design['pure_yield_subband_min'])
    return designs


if __name__ == '__main__':
    (OUT/'subband-design.json').write_text(json.dumps(run(), indent=2)+'\n')
