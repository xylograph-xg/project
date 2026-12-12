"""Hard-deletion bound using only retained rates and first entrance into an unknown state."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
from scipy.linalg import expm

from theory_lab.window_deletion.channel_audit import RUN, generator, read_model
from theory_lab.window_deletion.holdout_predictions import calculate, table
from theory_lab.cross_material_kinetics.window import modes
from theory_lab.window_deletion.window_bounds import weights


def shared_measure(hard, entrance, readout, edges):
    """Accumulate common photons per bin and all first hits since the excitation."""
    n = len(entrance)
    killed = hard + np.diag(entrance)
    block = np.zeros((n+2, n+2))
    block[:n, :n] = -killed
    block[n, :n] = readout
    block[n+1, :n] = entrance
    step = expm(block * (edges[1]-edges[0]))
    integrated = step[n:, :n]
    population = expm(-killed*edges[0])[:, 0]
    cumulative_hit = (expm(block*edges[0]))[-1, 0]
    photons, hits = [], []
    for _ in edges[:-1]:
        photon_mass, hit_mass = integrated @ population
        cumulative_hit += hit_mass
        photons.append(photon_mass)
        hits.append(cumulative_hit)
        population = step[:n, :n] @ population
    return np.array(photons), np.array(hits)


def threshold(weights_, base, budget):
    # The common marginal price is 1/level. Sort bins by the level at which they enter.
    order = np.argsort(base/weights_)
    a = weights_[order]
    b = base[order]
    levels = (budget + np.cumsum(b)) / np.cumsum(a)
    return levels[np.flatnonzero(levels >= b/a)[-1]]


def max_gain(weights_, base, budget):
    """Largest positive weighted log increment under every cumulative hit budget."""
    use = weights_ > 0
    a, b, q = weights_[use], base[use], budget[use]
    prices = []
    allocations = []
    spent = 0.
    first = 0
    while first < len(a):
        levels = [threshold(a[first:j], b[first:j], max(0., q[j-1]-spent))
                  for j in range(first+1, len(a)+1)]
        span = 1 + int(np.argmin(levels))
        end = first+span
        level = levels[span-1]
        prices.extend([1/level]*span)
        allocations.extend(np.maximum(0., a[first:end]*level-b[first:end]))
        spent = q[end-1]
        first = end
    # Any nonnegative prefix multipliers give a conservative dual value, even
    # with numerical error in a water level. Compute both primal and dual checks.
    price = np.array(prices)
    prefix_price = np.maximum(0., -np.diff(price, append=0.))
    effective = np.cumsum(prefix_price[::-1])[::-1]
    positive = a > effective*b
    gain = np.sum(a[positive]*(np.log(a[positive])-np.log(effective[positive])-np.log(b[positive]))
                  -a[positive]+effective[positive]*b[positive])
    upper = gain + prefix_price @ q
    x = np.array(allocations)
    assert np.all(np.cumsum(x) <= q+1e-12)
    primal = a @ (np.log(b+x)-np.log(b))
    assert abs(primal-upper) < 1e-9*max(1., abs(upper))
    return upper


def assess(hard, entrance, c, edges):
    assert np.allclose(np.diff(edges), np.diff(edges)[0])
    b, q = shared_measure(hard, entrance, c, edges)
    y, _ = shared_measure(hard, np.zeros_like(entrance), c, edges)
    w = -weights(edges)
    k = w @ np.log(y)
    result = dict(window_us=[edges[0], edges[-1]], hard_us=1/k, first_hit_by_window_end=q[-1],
                  shared_photons_in_window=sum(b), minimum_common_bin=float(min(b)))
    # A fully dark, irreversible exit from h realizes the common flux alone.
    # Factor the slowest pole out of each bin to preserve slopes below underflow.
    pole, amp = modes(hard + np.diag(entrance), np.eye(len(entrance))[0], c)
    width = np.diff(edges)
    factor = -np.expm1(-width[:,None]*pole)/pole
    scaled = (np.exp(-edges[:-1,None]*(pole-pole[0])) * factor) @ amp
    assert min(scaled) > 0
    log_common = -edges[:-1]*pole[0] + np.log(scaled)
    sink_rate = w @ log_common
    result.update(dark_sink_witness_us=1/sink_rate,
                  hard_relative_to_dark_sink_pct=100*(sink_rate/k-1),
                  common_min_log10_mass=min(log_common)/np.log(10.))
    if min(b) < 1.e-160 or k <= 0.:
        result.update(certified=False, reason="dark sink violates tolerance" if abs(sink_rate/k-1)>.10 else "tiny common bin mass or non-decay")
        return result
    assert np.all(q>=0.) and np.all(np.diff(q)>=-1e-13)
    centre = w @ np.log(b)
    rates = np.array([centre-max_gain(-w, b, q)-1e-11, centre+max_gain(w, b, q)+1e-11])
    result.update(rate_bounds_per_us=rates.tolist(), certified=bool(np.all(abs(rates/k-1)<=.1)))
    if rates[0]>0:
        result['relative_lifetime_pct']=(100*(rates/k-1)).tolist()
    return result


def main():
    output = {}
    for name in ('DQAO','DABNA-1'):
        j, loss, c = read_model(name)
        output[name] = assess(generator(j[:-1,:-1],loss[:-1]),j[-1,:-1],c[:-1],np.arange(1.,31.))
    for i,item in enumerate(calculate()):
        j = np.array(item['jumps_per_us'])
        loss = np.array(item['total_loss_per_us'])
        c = np.array([table()['kF(S1→S0)'][i]*1e-6, 0.])
        output[item['sample']] = assess(generator(j[:-1,:-1],loss[:-1]),j[-1,:-1],c,np.arange(10.,101.,5.))
    for name,start in [('early_control',10.),('late_control',500.)]:
        output[name] = assess(np.array([[.025]]),np.array([1.e-5]),np.array([.025]),np.arange(start,start+91,5.))
        # An admissible, time-homogeneous dark state returns to S at 1/250 us.
        model = generator(np.array([[0.,.004],[1.e-5,0.]]),np.array([.025,0.]))
        edges = np.arange(start,start+91,5.)
        y, _ = shared_measure(model,np.zeros(2),np.array([.025,0.]),edges)
        tau = -1/(weights(edges) @ np.log(y))
        output[name]["return_250us_witness"] = dict(full_window_lifetime_us=tau,
            hard_relative_pct=100*(output[name]["hard_us"]/tau-1))
    (RUN/'first-hit.json').write_text(json.dumps(output,indent=2,allow_nan=False)+'\n')
    for name,row in output.items():
        print(name,row['certified'],row.get('relative_lifetime_pct'),row['first_hit_by_window_end'])


if __name__ == '__main__':
    main()
