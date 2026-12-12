"""Profile the original D2/D3 digitisation model on subsets of the six bands."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import itertools
import json

import numpy as np

from theory_lab.gate_sensitivity.sensitivity import HERE

from theory_lab.spectral_channel_bounds import ASSET, BINS, raw_bands, read_traces
from theory_lab.spectral_channel_design import nonnegative_envelope


def boxes(trace, origin, centers, half):
    low, high = [nonnegative_envelope(trace, offset) for offset in [-.005, .005]]
    lower, upper = [], []
    for delta in centers:
        edges = origin + BINS + delta
        lower.append(raw_bands(low, edges, half, 0.)[1])
        upper.append(raw_bands(high, edges, half, 0.)[2])
    return np.array(lower), np.array(upper)


def ratio_bounds(traces, origins, centers, half):
    (pl, ph), (ql, qh) = [boxes(trace, peak, centers, half) for trace, peak in zip(traces, origins)]
    return ql[None,:,:] / ph[:,None,:], qh[None,:,:] / pl[:,None,:]


def critical(bounds, subset):
    lower, upper = bounds
    ratios = np.maximum.reduce([lower[:,:,i] for i in subset]) / np.minimum.reduce([upper[:,:,i] for i in subset])
    return max(1., float(ratios.min()))


def profile(traces, peaks, n, subsets):
    centers = -1 + (np.arange(n)+.5)*2/n
    outer, inner = [ratio_bounds(traces, peaks, centers, width) for width in [1/n, 0]]
    rows = []
    for subset in subsets:
        lower, upper = critical(outer, subset), critical(inner, subset)
        assert lower <= upper + 1e-12
        rows.append(dict(bands=[i+1 for i in subset], bracket=[lower, upper]))
    return rows


def main():
    data = read_traces()
    traces = [data[k] for k in ["Mes_D2", "Mes_D3"]]
    peaks = [float(x[y.argmax()]) for x,y in traces]
    subsets = [s for n in range(2,7) for s in itertools.combinations(range(6),n)]
    previous = json.loads((HERE / "../../spectral-channel-bounds/design-results.json").read_text())
    prior = previous["profile"]["Mes_D2/Mes_D3"]["64"]["critical_K"]
    check = profile(traces, peaks, 64, [tuple(range(6))])[0]
    assert np.allclose(prior, check["bracket"], atol=1e-12)
    rows = profile(traces, peaks, 256, subsets)
    best = [max((r for r in rows if len(r["bands"]) == n), key=lambda r: r["bracket"][0]) for n in range(2,7)]
    common_origin = profile(traces, [467.,467.], 256, [tuple(i-1 for i in r["bands"]) for r in best])
    # Construct one actual six-band transfer at a pair of feasible cell centers.
    centers = -1 + (np.arange(256)+.5)/128
    lo, hi = ratio_bounds(traces, peaks, centers, 0)
    k_grid = lo.max(axis=2) / hi.min(axis=2)
    i,j = np.unravel_index(k_grid.argmin(), k_grid.shape)
    relative = np.maximum(lo[i,j], hi[i,j].min())
    # Direct trapezoids on clipped traces, independent of the cumulative integral.
    direct = []
    for trace, origin, delta in zip(traces, peaks, [centers[i],centers[j]]):
        masses = []
        for eps in [-.005,.005]:
            x,y = nonnegative_envelope(trace, eps)
            edges = origin + BINS + delta
            bands = []
            for a,b in zip(edges,edges[1:]):
                k = np.r_[a,x[(x>a)&(x<b)],b]
                bands.append(float(np.trapezoid(np.interp(k,x,y),k)))
            masses.append(np.array(bands))
        direct.append(masses)
    (pl,ph),(ql,qh) = direct
    p = np.maximum(pl, ql/relative)
    q = relative*p
    assert np.all(p<=ph+1e-10) and np.all(q<=qh+1e-10) and np.all(q>=ql-1e-10)
    witness = dict(offsets_nm=[centers[i],centers[j]], normalized_transfer=(relative/relative.min()).tolist(),
                   reference_area=p.tolist(), target_area=q.tolist())
    assert abs(max(witness["normalized_transfer"]) - best[-1]["bracket"][1]) < 1e-10
    result = dict(witness=witness, pdf_sha256=ASSET, peak_nm=peaks, relative_edges=BINS.tolist(), divisions=256,
                  nominal467=common_origin, previous64=check, subsets=rows, best=best)
    (HERE/"calibration.json").write_text(json.dumps(result,indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
