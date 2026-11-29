"""Finite-window set inversion. Intensities are relative to the plotted zero-time peak."""
import csv
import json
import os
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import scipy
from scipy.integrate import quad
from scipy.ndimage import maximum_filter1d, minimum_filter1d
from scipy.optimize import least_squares, minimize

OUT = Path(os.environ.get("DONOR_WINDOW_OUT", Path(__file__).resolve().parents[1] / "../../process/fomula/research/donor-window"))
C0, C1 = 1/1.20, 1/1.15
CM = (C0+C1)/2
K = np.geomspace(.05, 2000., 1601)
PLT = {"area": "#de9346", "early": "#16827d", "full": "#67469e"}


def save(name, obj):
    (OUT / name).write_text(json.dumps(obj, indent=2, allow_nan=False, ensure_ascii=False,
        default=lambda v: v.tolist() if hasattr(v, "tolist") else str(v))+"\n")


def load():
    groups = {}
    with (OUT / "vectors.csv").open() as fh:
        for row in csv.DictReader(fh):
            key = row["panel"]+row["acceptor_pct"], row["kind"]
            groups.setdefault(key, []).append([float(row["t_us"]), float(row["I_over_I0"])])
    traces = {}
    for key, points in groups.items():
        t, s = np.array(points).T
        # A finite line width can quantize several vertices to the same abscissa.
        x, idx = np.unique(t, return_inverse=True)
        traces[key] = x, np.bincount(idx, weights=s)/np.bincount(idx)
    return traces


def average(rate, edges):
    edges = np.asarray(edges)
    a, b = edges[:-1], edges[1:]
    rate = np.atleast_1d(rate)[:, None]
    return np.exp(-rate*a)*(-np.expm1(-rate*(b-a)))/(rate*(b-a))


def observe(trace, cal, samples=128):
    t, s = trace
    steps = int(np.floor(t[-1]/.005 + 1e-8))
    edges = np.linspace(0, steps*.005, min(20, steps)+1)
    # Integrate on a uniform mesh with every gate edge present.
    x = np.linspace(0, edges[-1], samples*(len(edges)-1)+1)
    y = np.interp(x, t, s)/s[0]
    dt = cal["stroke_pt"]/2/cal["pt_per_us"]
    factor = 10**(cal["stroke_pt"]/cal["pt_per_decade"])
    n = int(np.ceil(dt/(x[1]-x[0])))
    # Include observations beyond the last selected gate where present.
    xp = x[0]+np.arange(-n, len(x)+n)*(x[1]-x[0])
    yp = np.interp(xp, t, s)/s[0]
    low = minimum_filter1d(yp, 2*n+1)[n:-n]/factor
    high = maximum_filter1d(yp, 2*n+1)[n:-n]*factor
    def bins(z):
        return ((z[1:]+z[:-1])/2).reshape(-1, samples).mean(axis=1)
    return edges, bins(y), bins(low), bins(high)


def select(a, op):
    if op == "area": return np.mean(a, axis=-1, keepdims=True)
    if op == "early": return a[..., :2]
    return a


def regions(obs, op, tol=1., ks=K, cs=None):
    edges, y, low, high = obs
    if cs is None: cs = np.linspace(C0, C1, 9)
    lo, hi = select(y-tol*(y-low), op), select(y+tol*(high-y), op)
    slices = []
    for c in cs:
        slow = select(average(c, edges), op)
        delta = slow-select(average(c+ks, edges), op)
        lower = np.maximum(0, np.max((slow-hi)/delta, axis=-1))
        upper = np.minimum(1, np.min((slow-lo)/delta, axis=-1))
        ok = lower <= upper
        if np.any(ok):
            slices.append(np.column_stack([ks[ok], lower[ok], upper[ok], np.full(ok.sum(), c)]))
        if np.all((slow >= lo) & (slow <= hi)):
            slices.append(np.array([[0., 0., 1., c]]))
    return np.vstack(slices) if slices else np.empty((0, 4))


def bounds(rows):
    if not len(rows): return None
    return dict(k=[min(rows[:, 0]), max(rows[:, 0])], w=[min(rows[:, 1]), max(rows[:, 2])])


def score(v, y, lo, hi):
    return np.where(v >= y, (v-y)/(hi-y), (v-y)/(y-lo))


def fit_model(obs, n):
    edges, y, lo, hi = obs
    # Use a bounded stick fraction to keep all three initial amplitudes physical.
    def unpack(p):
        c, w, k = p[0], p[1], np.exp(p[2])
        if n == 2: return c, np.array([1-w, w]), np.array([0., k])
        return c, np.array([1-w, w*p[3], w*(1-p[3])]), np.array([0., k, np.exp(p[4])])
    def res(p):
        c, ws, ks = unpack(p)
        return score(ws @ average(c+ks, edges), y, lo, hi)
    limits = [(C0, C1), (0., 1.), tuple(np.log([.05, 2000]))]
    if n == 3: limits += [(0., 1.), tuple(np.log([.05, 2000]))]
    best = None
    for k in (4., 20., 100., 500.):
        for w in (.4, .85, .99):
            p = [CM, w, np.log(k)]
            if n == 3: p += [.5, np.log(k/4)]
            ls = least_squares(res, p, bounds=np.array(limits).T, max_nfev=300)
            e = max(abs(res(ls.x)))
            opt = minimize(lambda q:q[-1], [*ls.x, e], method="SLSQP",
                bounds=limits+[(0., None)], constraints=[
                dict(type="ineq", fun=lambda q:np.r_[q[-1]-res(q[:-1]), q[-1]+res(q[:-1])])],
                options=dict(maxiter=180, ftol=1e-9))
            q = opt.x[:-1] if max(abs(res(opt.x[:-1]))) < e else ls.x
            rr = res(q)
            if best is None or max(abs(rr)) < best["max"]:
                c, ws, ks = unpack(q)
                order = np.argsort(ks)
                best = dict(c=c, weights=ws[order], rates=ks[order], max=max(abs(rr)), residual=rr)
    return best


def trace(t, p):
    return p["weights"] @ np.exp(-np.outer(p["rates"]+p["c"], t))


def examples():
    def mono_mix(t, w, k): return np.exp(-t)*(1-w+w*np.exp(-k*t))
    pars = [(.5, 1), (1, 1/3), (0, 0)]
    integ = [quad(mono_mix, 0, np.inf, args=p)[0] for p in pars]
    keep = [abs(z-.75) < 1e-10 for z in integ]
    assert keep == [True, True, False]
    t = np.linspace(0, .1, 101)
    truth = np.array([.25, .5, .25]) @ np.exp(-np.outer([1., 5., 21.], t))
    def err(p): return mono_mix(t, *p)-truth
    fit = least_squares(err, [.6, 10], bounds=([0, .05], [1, 2000]), gtol=1e-13)
    return dict(areas=integ, accepted=keep, at_one=[mono_mix(1, *p) for p in pars],
        synthetic=dict(w=fit.x[0], k=fit.x[1], max_abs=max(abs(fit.fun)),
                       rms=np.sqrt(np.mean(fit.fun**2)), at_one_bias=mono_mix(1,*fit.x)-sum(
                       np.array([.25,.5,.25])*np.exp(-np.array([1,5,21])))))


def main():
    tr = load()
    cal = json.loads((OUT/"calibration.json").read_text())["panels"]
    summary = {"checks": examples(), "conditions": {}, "control": {},
               "versions":dict(numpy=np.__version__, scipy=scipy.__version__,
                               matplotlib=matplotlib.__version__, python=sys.version.split()[0])}
    fig, axes = plt.subplots(2, 4, figsize=(12, 5.8), layout="constrained")
    with (OUT/"regions.csv").open("w") as fh, (OUT/"observations.csv").open("w") as oh:
        writer, observations = csv.writer(fh), csv.writer(oh)
        writer.writerow(["condition","operator","Kc_per_us","k_per_us","w_min","w_max"])
        observations.writerow(["condition","start_us","end_us","mean_I","low_graphic","high_graphic"])
        for j, panel in enumerate("RY"):
            t, s = tr[panel+"0","data"]
            summary["control"][panel] = -np.dot(t, np.log(s/s[0]))/np.dot(t,t)
            edges,y,lo,hi=observe(tr[panel+"0","data"],cal[panel])
            summary["control"][panel+"_endpoint_scores"]=[max(abs(score(average(c,edges)[0],y,lo,hi))) for c in (C0,C1)]
            for col, pct in enumerate((2,4,6,8)):
                key = panel+str(pct)
                obs = observe(tr[key,"data"], cal[panel])
                edges, y, lo, hi = obs
                for row in zip(edges[:-1],edges[1:],y,lo,hi): observations.writerow([key,*row])
                case = dict(T=edges[-1], area=np.dot(y,np.diff(edges)),
                    area_bounds=[np.dot(v,np.diff(edges)) for v in (lo,hi)], regions={})
                summary["conditions"][key] = case
                local = {}
                for op in PLT:
                    rows = regions(obs, op)
                    for k, a, b, c in rows: writer.writerow([key,op,c,k,a,b])
                    case["regions"][op] = bounds(rows)
                    local[op] = rows
                for n in (2,3): case[str(n)] = fit_model(obs,n)
                ax = axes[j,col]
                mid = (edges[:-1]+edges[1:])/2
                ax.fill_between(mid,lo,hi,color="#cbdcd9")
                ax.plot(mid,y,".",color="#123936",label="vector gate mean")
                for n, color, ls in [(2,"#d1711a","--"),(3,"#6446a0","-")]:
                    p = case[str(n)]
                    ax.plot(mid,p["weights"] @ average(p["rates"]+p["c"],edges),ls,color=color,label=f"{n} terms")
                ax.set(yscale="log",title=f"{panel} {pct}% + G {pct}%", xlabel="Time (µs)")
                if col == 0: ax.set_ylabel("Mean I / I(0)")
                if (j,col)==(0,0): ax.legend(fontsize=7)
                if key=="R4": detail(obs, local, key, tr, cal, case)
    fig.suptitle("Chang, Fig. 31 • experimental vector gates and model predictions\nShading: graphical reading envelope (not photon uncertainty)",fontsize=12)
    fig.savefig(OUT/"conditions.png",dpi=165)
    save("numbers.json",summary)


def detail(obs, local, key, tr, cal, case):
    edges,y,lo,hi = obs
    fig, axes = plt.subplots(1,3,figsize=(11,3.7),layout="constrained",sharey=True)
    for ax, (op,color) in zip(axes,PLT.items()):
        rows=local[op]
        for c in np.unique(rows[:,3]):
            subset=rows[rows[:,3]==c]
            ax.fill_between(subset[:,0],subset[:,1],subset[:,2],color=color,alpha=.35)
        if not len(rows): ax.text(.5,.48,"Empty set",transform=ax.transAxes,ha="center")
        ax.set(xscale="log",xlim=(.05,2000),ylim=(0,1.02),title=op, xlabel="Extra rate k (µs⁻¹)")
    axes[0].set_ylabel("Initial amplitude weight w")
    fig.suptitle("Red 4% + green 4% • Fig. 31a • union over control lifetime 1.15–1.20 µs\nAll selected gate means within the graphical envelope", fontsize=11)
    fig.savefig(OUT/"regions.png",dpi=180)
    obs2=observe(tr[key,"data"],cal["R"],samples=256)
    case["checks"]={op:{str(tol):bounds(regions(obs,op,tol)) for tol in (.5,1,2)} for op in PLT}
    case["refined"]={op:bounds(regions(obs2,op,ks=np.geomspace(.05,2000,3201),
                                              cs=np.linspace(C0,C1,17))) for op in PLT}
    # Choose two points on the *same* finite-area contour at the same Kc.
    base=average(CM,edges).mean()
    target=y.mean()
    def weight(k): return (base-target)/(base-average(CM+k,edges).mean())
    from scipy.optimize import brentq
    k0=brentq(lambda k:average(CM+k,edges).mean()-target,.05,2000)
    pairs=[(1.,k0),(weight(6*k0),6*k0)]
    case["area_pair"] = pairs
    author=observe(tr[key,"fit"],cal["R"])
    case["published_line_scores"]=[fit_model(author,n)["max"] for n in (2,3)]
    marker=json.loads((OUT/"panel-c.json").read_text())[key]
    k_upper=marker["rate_per_us"]*10**marker["marker_halfheight_log10"]
    case["minimum_area_at_panel_c"]=[float(np.sum(average(C1+k,edges)*np.diff(edges))) for k in (marker["rate_per_us"],k_upper)]
    fig,ax=plt.subplots(1,2,figsize=(9.4,3.9),layout="constrained")
    for kind,style,color in [("data","-","#a5aaa7"),("fit","-","#222222")]:
        t,s=tr[key,kind]
        ax[0].plot(t,s,style,lw=.9,color=color,label="published "+kind)
    for w,k in pairs:
        ax[0].plot(t,np.exp(-CM*t)*(1-w+w*np.exp(-k*t)),"--",label=f"w={w:.2f}, k={k:.1f}")
    ax[0].set(yscale="log",xlabel="Time (µs)",ylabel="I / I(0)",title="Equal finite area")
    ax[0].legend(fontsize=8)
    for n in (2,3):
        ax[1].plot((edges[:-1]+edges[1:])/2,case[str(n)]["residual"],"o-",ms=3,label=f"{n} terms")
    ax[1].axhspan(-1,1,color="#dbebe6",label="reading tolerance")
    ax[1].set(xlabel="Time (µs)",ylabel="Signed residual / reading tolerance",title="Full-window model check")
    ax[1].legend(fontsize=8)
    fig.suptitle("Chang Fig. 31a • red 4% + green 4% • rates in µs⁻¹")
    fig.savefig(OUT/"counterpair.png",dpi=180)


if __name__=="__main__":
    main()
