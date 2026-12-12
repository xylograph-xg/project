"""Single-pulse photon-bin enclosures using only reduced transient dynamics.

All generators are positive-diagonal column K with p'=-Kp. Output rates c are
a subset of the killing channels. Numerical evaluations are in double precision.
"""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
from theory_lab.window_deletion.channel_audit import RUN, read_model, generator
from theory_lab.window_deletion.holdout_predictions import calculate
from theory_lab.cross_material_kinetics.window import project, modes, bin_signal


def weights(edges):
    t = (edges[:-1] + edges[1:]) / 2
    return (t - t.mean()) / sum((t - t.mean())**2)


def box_rates(lo, hi, edges):
    if min(lo) <= 0:
        return None
    # Each per-bin log intensity varies independently in its closed interval.
    w = -weights(edges)
    low = np.minimum(w*np.log(lo), w*np.log(hi)).sum()
    high = np.maximum(w*np.log(lo), w*np.log(hi)).sum()
    return np.array([low,high])


def shared_rates(P, displacement, edges):
    # F_static(t)-F_full(t) is the SAME variable on both sides of an interior bin edge.
    lo, hi = P - displacement[1:], P + displacement[:-1]
    box = box_rates(lo, hi, edges)
    if box is None:
        return None
    w = weights(edges)
    k = -w @ np.log(P)
    low = np.minimum(w/lo, w/hi)
    high = np.maximum(w/lo, w/hi)
    deriv_low = np.r_[0.,low] - np.r_[high,0.]
    deriv_high = np.r_[0.,high] - np.r_[low,0.]
    lower = k + np.minimum(0,deriv_low) @ displacement
    upper = k + np.maximum(0,deriv_high) @ displacement
    return np.array([max(lower,box[0]), min(upper,box[1])])


def integral(poles, modes_, a, b):
    """Single-pulse optical mass in [a,b); supports arrays of interval endpoints."""
    a = np.maximum(0., np.asarray(a))[...,None]
    b = np.maximum(0., np.asarray(b))[...,None]
    return (np.exp(-poles*a) * -np.expm1(-poles*(b-a)) / poles) @ modes_


def compress(K, c, h, edges):
    init = np.eye(len(K))[0]
    static, init_s, c_s, atom = project(K,h,init,c)
    assert atom == 0 and edges[0] > 0
    poles, amp = modes(static,init_s,c_s)
    G_h = np.linalg.solve(K, np.eye(len(K))[h])
    mean = G_h[h]
    visits = np.linalg.solve(K, init)[h]
    hit = visits / mean
    q = hit * (c @ G_h)
    # Every trial d yields a valid upper bound. A finite search can only loosen it.
    offset = mean * np.geomspace(1.e-4, 1000, 401)
    bounds = []
    for t in edges:
        d = np.r_[0.,offset,t]
        earlier = integral(poles,amp,t-d,np.full_like(d,t))
        bounds.append(min(earlier + q * np.exp(-d/mean)))
    D = np.array(bounds)
    P = integral(poles,amp,edges[:-1],edges[1:])
    box = box_rates(P-D[1:], P+D[:-1], edges)
    tightened = shared_rates(P,D,edges)
    k = -weights(edges) @ np.log(P)
    out = dict(hit_probability=float(hit), after_hit_photon_probability=float(c@G_h),
               mean_local_us=float(mean), displacement=D.tolist(), reduced_bin_mass=P.tolist(),
               reduced_us=1/k)
    for label, val in [("box",box),("shared",tightened)]:
        out[label+"_error_interval_pct"] = (100*(val/k-1)).tolist() if val is not None else None
    return out


def quantize(results, name, j, loss, c, h, edges):
    K = generator(j, loss)
    info = compress(K,c,h,edges)
    pole, amp = modes(K,np.eye(len(K))[0],c)
    P = bin_signal(pole,amp,edges,[0],[1])*np.diff(edges)
    exact = -1 / (weights(edges) @ np.log(P))
    delta = 100*(info["reduced_us"]/exact-1)
    for key in ("box", "shared"):
        interval = info[key+"_error_interval_pct"]
        if interval is not None:
            assert interval[0]-1e-5 <= delta <= interval[1]+1e-5
    # Validate each photon bin, independent of slope cancellations.
    centre = np.array(info["reduced_bin_mass"])
    D = np.array(info["displacement"])
    assert np.all(centre - D[1:] <= P + 2e-10)
    assert np.all(P <= centre + D[:-1] + 2e-10)
    results.append(dict(sample=name,window_us=[edges[0],edges[-1]], exact_full_us=exact,
                        exact_relative_pct=delta,**info))


def run():
    results = []
    for name in ("DQAO","DABNA-1"):
        j, loss, c = read_model(name)
        quantize(results,name,j,loss,c,3,np.arange(1.,31.))
    for row in calculate():
        j,loss = np.array(row["jumps_per_us"]),np.array(row["total_loss_per_us"])
        # Reconstruct fluorescence from the authoritative calculated radiative rate.
        from theory_lab.window_deletion.holdout_predictions import table
        index = ("BNOO","BNSS","BNSeSe").index(row["sample"])
        c = np.array([table()["kF(S1→S0)"][index]*1e-6, 0.,0.])
        quantize(results,row["sample"],j,loss,c,2,np.arange(10.,101.,5.))
    (RUN/"occupation-bounds.json").write_text(json.dumps(results,indent=2,allow_nan=False)+"\n")
    for o in results:
        print(o["sample"],o["mean_local_us"],o["box_error_interval_pct"],o["shared_error_interval_pct"])


if __name__ == "__main__":
    run()
