"""First RISC before loss under a paired change in internal conversion rates."""
from itertools import combinations, permutations
import json
from research_paths import RESEARCH

import numpy as np
from scipy.linalg import expm
from scipy.optimize import brentq, linprog


RUN = RESEARCH / "triplet-exchange-response"
STATES = ['S1', 'S2', 'T1', 'T2']


def excursion(exchange, exits, loss, entry, gate=0.):
    """Rows are source states. Columns of exits are distinct first-arrival ports."""
    stop = exchange.sum(axis=1) + exits.sum(axis=1) + loss
    killed = np.diag(stop) - exchange
    probability = entry @ np.linalg.solve(killed + gate*np.eye(len(stop)), exits)
    return killed, probability


def two_triplets(u, v):
    return np.array([[0., u], [v, 0.]])


def oqao():
    previous = json.loads((RUN/'../triplet-quenching/results.json').read_bytes())
    source = json.loads((RUN/'../triplet-identifiability/oqao.json').read_bytes())
    out = {}
    for solvent, values in previous.items():
        r = 1/source['solvent'][solvent]['tau_and_reported_half_width_us'][0][0]
        exits = np.array([[r], [0.]])
        variants = {}
        for key, fit in values['variants'].items():
            exchange = two_triplets(fit['exchange_early_late'], fit['exchange_late_early'])
            loss = np.maximum([fit['early_loss'], fit['late_loss']], 0.)
            gates = {}
            for s in (0., .01, 1.):
                probabilities = [excursion(g*exchange, exits, loss, np.array([1., 0.]), s)[1][0]
                                 for g in (1., 2.)]
                gates[str(s)] = dict(baseline=probabilities[0], doubled=probabilities[1],
                                     fractional_change=probabilities[1]/probabilities[0]-1)
            variants[key] = gates
        out[solvent] = variants
    return out


def affinities(rates):
    """All unoriented simple cycles on the supplied complete bidirected graph."""
    n = len(rates)
    log_ratio = np.zeros((n, n))
    for i, j in combinations(range(n), 2):
        log_ratio[i, j] = np.log(rates[i, j]/rates[j, i])
        log_ratio[j, i] = -log_ratio[i, j]
    cycles = {}
    for m in range(3, n+1):
        for cycle in permutations(range(n), m):
            if cycle[0] != min(cycle) or cycle[1] > cycle[-1]:
                continue
            affinity = sum(log_ratio[i, j] for i, j in zip(cycle, cycle[1:]+cycle[:1]))
            name = ' → '.join(STATES[i] for i in cycle)
            cycles[name] = dict(affinity=affinity, rate_factor=np.exp(abs(affinity)/(2*m)))
    # Independently solve the minimax fit with one log weight per state.
    rows, rhs = [], []
    for i, j in permutations(range(n), 2):
        row = np.zeros(n+1)
        row[j], row[i], row[-1] = 1., -1., -2.
        rows.append(row)
        rhs.append(log_ratio[i, j])
    lp = linprog([0.]*n+[1.], A_ub=rows, b_ub=rhs,
                 bounds=[(0, 0)]+[(None, None)]*(n-1)+[(0, None)], method='highs')
    assert lp.success
    factor = np.exp(lp.fun)
    assert np.isclose(factor, max(c['rate_factor'] for c in cycles.values()))
    return dict(cycles=cycles, common_minimum_factor=factor,
                extremal_cycle=max(cycles, key=lambda k:cycles[k]['rate_factor']))


def material(table):
    rates = np.zeros((4, 4))
    for key, value in table['internal'].items():
        i, j = (STATES.index(x) for x in key.split('-'))
        rates[i, j] = value
    entry = rates[:2, 2:]
    entry = entry/entry.sum(axis=1, keepdims=True)
    exits = rates[2:, :2]
    loss = np.array(table['triplet_loss'])
    result = affinities(rates)
    ratio = rates[2, 3]/rates[3, 2]
    weights = np.array([1., ratio])
    reciprocal = (weights[:, None]*exits).T
    reciprocal /= reciprocal.sum(axis=1, keepdims=True)
    result.update(entry=entry.tolist(), reciprocal_entry=reciprocal.tolist())
    for s in (0., 1e6):
        ports = [excursion(g*rates[2:, 2:], exits, loss, entry, s)[1] for g in (1., 2.)]
        result[f'gate_{s:g}_per_s'] = dict(published=ports[0].tolist(),
                                            difference=(ports[1]-ports[0]).tolist())
    return result


def tests_of_time_gates():
    exits = np.array([[4.], [1.]])
    reciprocal_start = np.array([.8, .2])  # reciprocal for equally weighted triplets
    moments = []
    matrices = []
    for g in (1., 2.):
        k, _ = excursion(g*two_triplets(1., 1.), exits, np.zeros(2), reciprocal_start)
        m = np.linalg.solve(k, np.ones(2))
        moments.append([reciprocal_start@m, 2*reciprocal_start@np.linalg.solve(k, m)])
        matrices.append(k)

    def cdf_difference(t):
        return float(reciprocal_start@(expm(-t*matrices[0])-expm(-t*matrices[1]))@np.ones(2))

    root = brentq(cdf_difference, .1, 5.)
    # Independent initial preparation, now with rate-dependent loss.
    loss, exits = np.array([4., .5]), np.array([[4.], [1.5]])
    start = np.array([2/3, 1/3])
    signs = {}
    for s in (0., 1.6, 2.5, 4., 10.):
        vals = [excursion(g*two_triplets(1., 1.), exits, loss, start, s)[1][0] for g in (1., 2.)]
        signs[s] = vals[1]-vals[0]
    return dict(lossless_mean_and_second_moments=moments, cdf_crossing=root,
                cdf_difference={t:cdf_difference(t) for t in (.1, 1., 3.)},
                independently_prepared_gate_differences=signs)


if __name__ == '__main__':
    tables = json.loads((RUN/'rates-input.json').read_bytes())
    out = dict(oqao=oqao(), material={key:material(t) for key,t in tables['materials'].items()},
               counterexamples=tests_of_time_gates())
    print(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False))
