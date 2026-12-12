"""Cross-check NPB witnesses without the optimization matrices used to fit them."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.special import exprel, gammaln, logsumexp, xlog1py, xlogy

from theory_lab.npb_gate_assay import evaluate
from theory_lab.npb_pair_subband import calculate
from theory_lab.npb_paired_color import classify
from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_step_flux import write_receipt


def read(name):
    return json.loads((OUT / name).read_text())


def integrate_witness(doc, centered):
    """Propagate the terminal population backwards, then integrate each physical gate."""
    rows = sorted((t, ch, val) for ch, series in zip(('PH', 'DF'), load_series(85))
                  for t, val in series if 1 <= t <= 300)
    times = np.array([x[0] for x in rows])
    is_ph = np.array([x[1] == 'PH' for x in rows])
    values = np.array([x[2] for x in rows])
    target = np.flatnonzero(is_ph)[0]
    starts, stops = (.95*times, 1.05*times) if centered else (times, 1.1*times)
    terminal_time = max(stops) * (1 + doc.get('delta_label', 0))
    w = doc['witness']
    if 'chosen_opens_ms' in w:
        starts = np.array(w['chosen_opens_ms'])
        assert max(abs(starts / times - 1)) <= doc['delta_label'] + 1e-10
        stops = 1.1*starts
    if 'flux_strips_ms' in w:
        k, c, ell = w['k_per_ms'], w['constant_conversion'], 0.
        blocks = np.array(w['flux_strips_ms'])
        heights = np.array(w['collision_loss_mass']) / (c*np.diff(blocks)[:, 0])
        edges = blocks.ravel()
    else:
        k, c, ell = w['parameters']
        edges = np.array(w['steps_ms'] if 'steps_ms' in w else w['knots_ms'])
    grid = np.unique(np.r_[starts, stops, terminal_time, edges])
    lengths = np.diff(grid)
    mid = (grid[1:] + grid[:-1])/2
    if 'flux_strips_ms' in w:
        flux = ((mid[:, None] >= blocks[:, 0]) & (mid[:, None] < blocks[:, 1])) @ heights
    elif 'steps_ms' in w:
        flux = (mid[:, None] < edges) @ np.array(w['step_heights'])
    else:
        index = np.searchsorted(edges, mid, side='right') - 1
        flux = np.array(w['flux_by_cell'])[np.clip(index, 0, len(edges)-2)]
    assert flux.min() >= -1e-7
    if 'R' in doc or 'r' in doc:
        assert np.all(flux <= doc.get('R', doc.get('r')) * np.minimum.accumulate(flux) + 1e-6)
    gx, gw = np.polynomial.legendre.leggauss(8)
    right_population = w['terminal_ph']
    integrals = np.empty(len(lengths))
    for j in reversed(range(len(lengths))):
        h = lengths[j]
        t = h*(gx+1)/2
        ph = right_population*np.exp(k*t) + c*flux[j]*t*exprel(k*t)
        integrals[j] = h*(gw @ ph)/2
        right_population = right_population*np.exp(k*h) + c*flux[j]*h*exprel(k*h)
    inside = (grid[:-1] >= starts[:, None]) & (grid[1:] <= stops[:, None])
    width = stops-starts
    df = (inside @ (flux*lengths))/width
    q = (inside @ integrals)/width + ell*df
    residual = np.where(is_ph, q, df)/values - 1
    error = float(max(abs(residual)))
    reference = next(w[a] for a in ('max_relative_error', 'upper', 'eps') if a in w)
    assert abs(error-reference) < 1e-6, (error, reference)
    result = dict(gates=len(rows), max_relative_error=error, discrepancy=abs(error-reference))
    if 'fraction' in w:
        fraction = ell * df[target]/q[target]
        assert abs(fraction-w['fraction']) < 1e-7
        result['first_PH_fraction'] = fraction
    return result


def tail(n, p, cut, above):
    """Sum binomial mass directly over the rejection region in log space."""
    x = np.arange(cut+1, n+1) if above else np.arange(0, cut+1)
    lp = gammaln(n+1)-gammaln(x+1)-gammaln(n-x+1) + xlogy(x, p) + xlog1py(n-x, -p)
    return float(np.exp(logsumexp(lp)))


def verify():
    scalar = {}
    for name in ('opening-step-flux-refined', 'centered-step-flux', 'raw-monotone-fraction',
                 'centered-monotone-fraction', 'projected-R1p1', 'projected-R1p5', 'projected-R2',
                 'timing-1pct', 'timing-3pct', 'fraction-R1p1', 'fraction-R1p5', 'fraction-R2'):
        entry = read(name+'.json')
        scalar[name] = integrate_witness(entry, entry.get('centered', False))
    for entry in read('unrestricted-flux.json'):
        scalar['unrestricted-'+str(entry['centered'])] = integrate_witness(entry, entry['centered'])
    pair = calculate()
    assert pair == read('early-pair-subband.json')
    red = read('reference-uncertainty.json')['calibration_cases'][0]
    counts = {}
    for tag, plan, lo, hi in [('explicit_pair', pair['count_design'], pair['leak_model_p_upper'],
                                pair['pure_model_p_lower']),
                               ('full_monotone', red['plan'], red['p_upper'], red['p_lower'])]:
        n, cut = plan['parent_signal_photons'], plan['cutoff']
        risk = [tail(n, lo, cut, True), tail(n, hi, cut, False)]
        assert max(risk) < .05 and np.allclose(risk, [plan['max_false_yield'], plan['max_false_leak']])
        counts[tag] = dict(n=n, cutoff=cut, wrong_sides=risk)
    full = read('reactive-yield.json')['sufficient_joint_plans'][0]
    miss, size = [], []
    for branch in full['components'].values():
        n, cut = branch['n'], branch['cutoff']
        above = branch['reject'] == 'above'
        size.append(tail(n, branch['null_boundary'], cut, above))
        miss.append(tail(n, branch['design_probability'], cut, not above))
    assert max(size) <= .05 and sum(miss) <= .05
    counts['reactive_joint'] = dict(n=sum(v['n'] for v in full['components'].values()),
                                    size_bound=max(size), power_bound=1-sum(miss))
    paired = read('paired-color.json')
    plan = paired['discordant_count_plan']
    n, cut = plan['parent_signal_photons'], plan['cutoff']
    pair_size = tail(n, .5, cut, False)
    pair_miss = tail(n, paired['discordant_target_only_upper'], cut, True)
    assert max(pair_size, pair_miss) < .05
    with TemporaryDirectory() as scratch:
        marks = Path(scratch) / 'marks.txt'
        for count, expected in [(cut, 'leak_endpoint'), (cut+1, 'pure_endpoint')]:
            marks.write_text('1 1\n' + '0 1\n'*count + '1 0\n'*(n-count) + '0 0\n')
            actual = classify(marks, plan)
            assert actual['decision'] == expected and actual['input_pairs_used'] == n+1
        marks.write_text('1 1\n0 0\n')
        assert classify(marks, plan)['decision'] == 'inconclusive'
    counts['paired_color'] = dict(discordant_pairs=n, cutoff=cut, size=pair_size, miss=pair_miss)
    assay = evaluate(read('assay-example.json'), OUT)
    assert assay == read('assay-response-check.json')['nominal']
    satellite = read('assay-response-check.json')
    assert evaluate(satellite['early_satellite_input'], OUT) == satellite['early_satellite_output']
    registry = read('reverse-index.json')
    pdf = next(OUT / name for name in registry['inputs'] if name.endswith('/source.pdf'))
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    assert digest == pdf.parent.name
    dbs = {}
    for db in sorted(OUT.glob('*.sqlite3')):
        with sqlite3.connect(db.resolve().as_uri()+'?mode=ro', uri=True) as con:
            status = con.execute('pragma integrity_check').fetchall()
        assert status == [('ok',)]
        dbs[db.name] = 'ok'
    return dict(source_pdf_sha256=digest, original_figures=['6.4','6.6(a)'], gate_histories=scalar,
                two_ODE_solutions_both_conventions_checked=True, exact_count_risks=counts,
                replayed_calibrated_gate_examples=2, database_integrity=dbs,
                scope='核验可行见证、独立积分和计数尾概率。全局优化下界沿用计算回执；未重复完整参数搜索。')


if __name__ == '__main__':
    write_receipt(OUT / 'verification-summary.json', verify())
