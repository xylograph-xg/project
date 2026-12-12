"""Profile a known monomer loss rate against non-overlapping gated NPB decays."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import argparse
from theory_lab.box_search import search_boxes
import json
import time

import numpy as np
from scipy.optimize import brentq, minimize
from scipy.special import exprel

from theory_lab.npb_photon_balance import OUT, load_series
from theory_lab.npb_raw_gates import Gates
from theory_lab.npb_step_flux import StepMoments, initial_box, write_receipt


def raw_gates(centered):
    gates = Gates.from_curves(*load_series(85))
    if centered:
        gates.stop = 1.05*gates.start
        gates.start = .95*gates.start
    return gates


def pure_yield(gates, k):
    a, b, value = [v[gates.ph] for v in (gates.start, gates.stop, gates.value)]
    if np.any(a[1:] < b[:-1]):
        raise ValueError("The exact order test requires disjoint PH gates")
    # Average exp(-k*t) on each finite gate, evaluated in log scale.
    logmean = -k*a + np.log(exprel(-k*(b-a)))
    target = np.log(value)-logmean
    violation = np.triu(target[None, :]-target[:, None], 1)
    i, j = np.unravel_index(np.argmax(violation), violation.shape)
    eps = np.tanh(violation[i, j]/2)
    # A running suffix maximum of the lower envelope constructs a monotone q.
    q = np.maximum.accumulate((target+np.log(2.)-np.logaddexp(0.,violation[i,j]))[::-1])[::-1]
    rel = np.expm1(logmean+q-np.log(value))
    assert np.max(abs(rel)) <= eps+1e-10 and np.all(np.diff(q) <= 0)
    return dict(k_per_ms=k, eps=eps, limiting_open_ms=[a[i], a[j]],
                log_q_on_ph_gates=q.tolist(), max_error=max(abs(rel)))


def pure_profiles():
    result = {}
    for name, centered in [('opening', False), ('centered', True)]:
        gates = raw_gates(centered)
        profiles = [pure_yield(gates, k) for k in (0., 1/150, 1/200, 1/243, 1/400, 1/1000, 1/3000)]
        bounds = []
        for eps in (.05, .10, .15, .20):
            k = brentq(lambda rate: pure_yield(gates, rate)['eps']-eps, 0, .1, xtol=1e-14)
            bounds.append(dict(input_eps=eps, min_lifetime_ms=1/k, **pure_yield(gates, k)))
        result[name] = dict(fixed_k=profiles, tolerance_inversion=bounds)
    write_receipt(OUT/'lifetime-gates.json', result)


def constant_maximum(centered, split, eps, gap, budget, tag):
    gates = raw_gates(centered)
    moments = StepMoments(gates, split)
    root = initial_box(eps, gates)
    samples = []
    # Each fixed-k profile supplies an attainable point only.
    previous = np.array([.011,.052])
    for k in (0.,1/3000,1/1000,1/400,1/243,.0047,.005,.0055,.006):
        fit = minimize(lambda p: moments.optimize([k,*p]), previous,
                       method='Nelder-Mead', bounds=list(zip(root[0,1:],root[1,1:])),
                       options={'maxiter':180,'xatol':1e-7,'fatol':1e-8})
        witness = moments.optimize([k,*fit.x],witness=True)
        samples.append(witness)
        previous = fit.x
    feasible=[s for s in samples if s['upper']<=eps]
    if not feasible:
        raise ValueError("No anchor in the allowed tolerance")
    best=max(feasible,key=lambda s:s['parameters'][0])
    start = time.monotonic()
    def bound(lo, hi):
        return -hi[0] if moments.optimize(lo, hi) <= eps + 1e-7 else np.inf

    def probe(mid):
        candidate = moments.optimize(mid, witness=True)
        return candidate if candidate['upper'] < eps else None

    states = search_boxes(root, budget, gap, bound,
                         best, lambda w: -w["parameters"][0],
                         probe, every=32)
    for count, lower, active, best, status in states:
        write_receipt(OUT/(tag+'.json'),dict(eps=eps,centered=centered,split=split,
                      k_lower=best['parameters'][0],k_upper=-lower,target_gap_per_ms=gap,
                      boxes=count,active_boxes=active,elapsed_seconds=time.monotonic()-start,
                      **status,witness=best,fixed_k=samples))


def refine_anchors():
    result={}
    for label,centered in [('opening',False),('centered',True)]:
        saved=json.loads((OUT/(label+'-constant-lifetime.json')).read_text())
        moments=StepMoments(raw_gates(centered),saved['split'])
        root=initial_box(saved['eps'],moments.gates)
        best=saved['witness']
        low=best['parameters'][0]
        high=saved['k_upper']
        for _ in range(15):
            mid=(low+high)/2
            fit=minimize(lambda p:moments.optimize([mid,*p]),best['parameters'][1:],
                         method='Nelder-Mead',bounds=list(zip(root[0,1:],root[1,1:])),
                         options={'maxiter':160,'xatol':1e-8,'fatol':1e-8})
            candidate=moments.optimize([mid,*fit.x],witness=True)
            if candidate['upper']<=saved['eps']:
                low=mid
                best=candidate
            else:
                high=mid
        # Only the saved global enclosure supplies an upper bound on k.
        result[label]=dict(eps=saved['eps'],attained_k=low,global_upper_k=saved['k_upper'],
                           shortest_lifetime_bracket_ms=[1/saved['k_upper'],1/low],witness=best)
    write_receipt(OUT/'lifetime-anchors.json',result)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--constant',action='store_true')
    parser.add_argument('--anchors',action='store_true')
    parser.add_argument('--centered',action='store_true')
    parser.add_argument('--split',type=int,default=2)
    parser.add_argument('--eps',type=float,default=.2)
    parser.add_argument('--gap',type=float,default=.000035)
    parser.add_argument('--boxes',type=int,default=75000)
    parser.add_argument('--tag',default='constant-lifetime')
    args=parser.parse_args()
    if args.anchors:
        refine_anchors()
    elif args.constant:
        constant_maximum(args.centered,args.split,args.eps,args.gap,args.boxes,args.tag)
    else:
        pure_profiles()
