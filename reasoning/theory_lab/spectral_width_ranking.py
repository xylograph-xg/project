"""Compare widths on the original Ir spectra and match the published PL/EL bands."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import csv
import hashlib
import json
import re
import zipfile
from xml.etree import ElementTree as ET

import numpy as np
from scipy.integrate import cumulative_trapezoid
from scipy.optimize import least_squares

from theory_lab.emission_lineshapes import ASSET, HC, NAMES, OUT as PRIOR, PDF, fit_band, plt, pymupdf, shape

OUT = PRIOR.parent / "spectral-width-ranking"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
MODELS = ("gauss", "lorentz", "lognormal")


def sheet(book, number):
    with zipfile.ZipFile(book) as archive, archive.open(f"xl/worksheets/sheet{number}.xml") as stream:
        for _, row in ET.iterparse(stream):
            if row.tag == NS+"row":
                cells = {re.sub(r"\d+", "", c.get("r")): float(c.findtext(NS+"v"))
                         for c in row if c.findtext(NS+"v") is not None and c.get("t") != "s"}
                yield int(row.get("r")), cells
                row.clear()


def feature_matrix(number):
    data = {}
    for row, cells in sheet(OUT/"ir-features.xlsx", number):
        if row == 2:
            nn = {k:int(v) for k,v in cells.items()}
        if row >= 3 and "B" in cells:
            cn = int(cells.pop("B"))
            data.update({(cn,nn[k]):v for k,v in cells.items() if k in nn})
    return data


def halfpoints(x, y):
    top = int(np.argmax(y))
    half = y[top]/2
    below = np.flatnonzero(y < half)
    lo, hi = below[below < top], below[below > top]
    if not len(lo) or not len(hi):
        return None
    def cross(i, j):
        return x[i] + (half-y[i])*(x[j]-x[i])/(y[j]-y[i])
    return cross(lo[-1],lo[-1]+1), cross(hi[0]-1,hi[0])


def quantiles(x, y):
    cumulative = cumulative_trapezoid(np.maximum(y,0), x, initial=0)
    if cumulative[-1] <= 0:
        raise ValueError("empty band")
    return np.interp([.25,.5,.75],cumulative/cumulative[-1],x)


def log_width(x, y):
    lo, _, hi = quantiles(x, y)
    return np.log(hi/lo)


def missing_tail_bounds(x, y, epsilon):
    """Extrema of log interquartile width if at most epsilon of total mass is off-window."""
    cdf = cumulative_trapezoid(np.maximum(y,0), x, initial=0)
    cdf /= cdf[-1]
    quartiles=np.array([.25,.75])
    # The three vertices are no missing mass, all missing on the blue side, all on the red.
    vertices = [quartiles, (quartiles-epsilon)/(1-epsilon), quartiles/(1-epsilon)]
    central=(cdf[:-1]>=vertices[1][0]) & (cdf[:-1]<=vertices[2][1])
    if np.any(np.diff(cdf)[central]<=0):
        raise ValueError("quantile interpolation across a central zero-mass interval")
    widths = []
    for start,end in zip(vertices,vertices[1:]+vertices[:1]):
        fractions=[0.,1.]
        for a,b in zip(start,end):
            if a != b:
                knots=cdf[(cdf>min(a,b))&(cdf<max(a,b))]
                fractions.extend((knots-a)/(b-a))
        u,v = (start+(end-start)*np.asarray(fractions)[:,None]).T
        widths.extend(np.log(np.interp(v,cdf,x)/np.interp(u,cdf,x)))
    return min(widths),max(widths)

def shape_jacobian(name, w, center, width, height, log_rho=0.):
    x = (w - center) / width
    value = shape(name, w, center, width, height, log_rho)
    if name == "Lorentzian":
        dx = -8*x*value/(1 + 4*x*x)
    elif name == "Gaussian" or abs(log_rho) < 1e-8:
        dx = -8*np.log(2)*x*value
    else:
        u = 2*np.sinh(log_rho)*x
        keep = u > -1
        q = np.log1p(u[keep])/log_rho
        factor = -2*np.log(2)*q*value[keep]/log_rho
        dx = np.zeros_like(value)
        dr = np.zeros_like(value)
        dx[keep] = factor*2*np.sinh(log_rho)/(1+u[keep])
        dr[keep] = factor*(2*x[keep]*np.cosh(log_rho)/(1+u[keep]) - q)
    columns = [-dx/width, -dx*x/width, value/height]
    if name == NAMES[2]:
        columns.append(dr if abs(log_rho) >= 1e-8 else np.zeros_like(value))
    return np.column_stack(columns)


def fit_width(name, w, y, start_width):
    start = [w[np.argmax(y)],np.clip(start_width,3,300),1.]
    lower, upper = [w[0],1,.05], [w[-1],400,2.]
    seeds = [start]
    if name == NAMES[2]:
        seeds = [start+[s] for s in (-.4,.4)]
        lower.append(-2)
        upper.append(2)
    fits = [least_squares(lambda p: shape(name,w,*p)-y, s, bounds=(lower,upper),
                          jac=lambda p: shape_jacobian(name,w,*p), max_nfev=180) for s in seeds]
    fits = [f for f in fits if f.success]
    if not fits:
        return None
    best = min(fits,key=lambda f:f.cost)
    if np.any(best.active_mask):
        return None
    return best.x[1]


def analyse_ir():
    integral, em50 = feature_matrix(6), feature_matrix(3)
    raw = PRIOR/"ir-spectroscopy.xlsx"
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == "f69ffcfe7ea2a07eab6a44767eab1481706a9589801f514935fa6be816edd617"
    groups = sorted(set(nn for cn,nn in integral))[3::4]
    records = []
    for n,cells in sheet(raw,1):
        if n == 2:
            cols = list(cells)
            w = np.array([cells[k] for k in cols])
            assert np.array_equal(w,np.arange(400.,800.,.5))
        if n < 3:
            continue
        key = (int(cells["B"]),int(cells["C"]))
        row = dict(cn=key[0],nn=key[1],split="held" if key[1] in groups else "dev",
                   integral=integral.get(key),status="missing_integral")
        records.append(row)
        if row["integral"] is None:
            continue
        if row["integral"] <= 50000:
            row["status"] = "low_integral"
            continue
        y = np.array([cells[k] for k in cols])
        assert np.isfinite(y).all() and y.max() > 0
        y /= y.max()
        e, ye = HC/w[::-1], (y*w**2/HC)[::-1]
        nw, ew = halfpoints(w,y), halfpoints(e,ye)
        if nw is None or ew is None:
            row["status"] = "no_half_crossing"
            continue
        row.update(peak=w[y.argmax()], peak_ev_nm=HC/e[ye.argmax()],
                   direct_nm=nw[1]-nw[0], naive_ev=HC/nw[0]-HC/nw[1], direct_ev=ew[1]-ew[0],
                   log50=log_width(w,y), log50_energy=log_width(e,ye),
                   log50_trim=log_width(w[20:-20],y[20:-20]), log50_offset=log_width(w,y-.01),
                   author_em50=em50.get(key), calc_em50=HC/quantiles(w,y)[1])
        for percent in (1,2,5):
            row[f"lo{percent}"],row[f"hi{percent}"]=missing_tail_bounds(w,y,percent/100)
        # Censor two observed tails, then check the bound against the known wider spectrum.
        crop=(w>=425)&(w<=750)
        positive=np.maximum(y,0)
        missing=1-np.trapezoid(positive[crop],w[crop])/np.trapezoid(positive,w)
        row["censor_fraction"]=missing
        if 0<missing<.25:
            lower,upper=missing_tail_bounds(w[crop],y[crop],missing)
            row["censor_checked"]=int(lower-1e-12<=row["log50"]<=upper+1e-12)
        for label,name in zip(MODELS,NAMES):
            row[label] = fit_width(name,w,y,row["direct_nm"])
        row["status"] = "ok" if all(row[k] is not None for k in MODELS) else "fit_boundary_or_failure"
    keys = {(r["cn"],r["nn"]) for r in records}
    assert len(records)==len(keys)==1440 and keys.issuperset(integral)
    columns = list(dict.fromkeys(k for r in records for k in r))
    with (OUT/"ir-widths.tsv").open("w") as dst:
        writer = csv.DictWriter(dst,fieldnames=columns,delimiter="\t")
        writer.writeheader()
        writer.writerows(records)
    return records, groups


def compare(rows, first, second, same_color=False):
    a,b,peak = np.array([[r[first],r[second],r["peak"]] for r in rows]).T
    i,j = np.triu_indices(len(a),1)
    if same_color:
        keep = abs(peak[i]-peak[j]) <= 5
        i,j = i[keep],j[keep]
    signs = np.sign(a[i]-a[j])*np.sign(b[i]-b[j])
    stats = dict(discordant=int(sum(signs<0)),tied=int(sum(signs==0)),pairs=len(i),
                 discord_pct=round(float(100*np.mean(signs<0)),3))
    if same_color:
        keep=(abs(a[i]-a[j])>=2) & (abs(b[i]-b[j])>=.010)
        stats["with_margins"] = dict(pairs=int(sum(keep)),discordant=int(sum(signs[keep]<0)))
        flips=np.flatnonzero(keep & (signs<0))
        if len(flips):
            t=flips[np.argmax(abs(a[i[flips]]-a[j[flips]]))]
            stats["example"]=[[rows[s][k] for k in ("cn","nn","peak",first,second)] for s in (i[t],j[t])]
    else:
        k = int(np.ceil(len(a)*.1))
        # Keep tied observations at the cutoff if a future release has any.
        aa,bb = a<=np.sort(a)[k-1], b<=np.sort(b)[k-1]
        stats.update(narrow_k=k,size_a=int(sum(aa)),size_b=int(sum(bb)),overlap=int(sum(aa & bb)))
    return stats


def summary(rows, groups):
    from collections import Counter
    result = dict(held_nn=groups,read=len(rows),status=Counter(r["status"] for r in rows))
    comparisons = [("direct_nm","direct_ev"),("naive_ev","direct_ev"),
                   *[("direct_nm",k) for k in MODELS],("log50","log50_trim"),("log50","log50_offset")]
    for threshold in (50000,100000,200000):
        eligible=[r for r in rows if (r["integral"] or 0)>threshold]
        subsets = {"all":[r for r in eligible if r["status"]=="ok"]}
        if threshold==100000:
            for label in ("dev","held"):
                subsets[label]=[r for r in subsets["all"] if r["split"]==label]
        result[str(threshold)]=dict(eligible=len(eligible),excluded=Counter(r['status'] for r in eligible if r['status']!='ok'))
        for label,sub in subsets.items():
            detail=dict(n=len(sub))
            for a,b in comparisons:
                detail[a+"/"+b]=compare(sub,a,b)
            detail["within5nm"]=compare(sub,"direct_nm","direct_ev",True)
            result[str(threshold)][label]=detail
        if threshold != 100000:
            continue
        sub = subsets["all"]
        result["tail_scenarios"]={}
        for percent in (1,2,5):
            lo=np.array([r[f"lo{percent}"] for r in sub])
            hi=np.array([r[f"hi{percent}"] for r in sub])
            k=int(np.ceil(len(sub)/10))
            rank_best=1+np.sum(hi[None,:]<lo[:,None],axis=1)
            rank_worst=np.sum(lo[None,:]<=hi[:,None],axis=1)
            # Each disjoint pair occurs exactly once in this directed comparison.
            result["tail_scenarios"][percent]=dict(certain_pairs=int(np.sum(hi[None,:]<lo[:,None])),
                possible_top=int(sum(rank_best<=k)),certain_top=int(sum(rank_worst<=k)))
            if percent==2:
                with (OUT/"tail-ranks.tsv").open("w") as stream:
                    table=csv.writer(stream,delimiter="\t")
                    table.writerow(["cn","nn","window_log50","lower","upper","best_rank","worst_rank"])
                    for i in np.argsort([r["log50"] for r in sub]):
                        table.writerow([sub[i]["cn"],sub[i]["nn"],sub[i]["log50"],lo[i],hi[i],rank_best[i],rank_worst[i]])
        result["censor_test"]=dict(checked=sum("censor_checked" in r for r in sub),
                                   covered=sum(r.get("censor_checked",0) for r in sub))
        result["med_abs_axis_peak_shift_nm"]=float(np.median([abs(r["peak_ev_nm"]-r["peak"]) for r in sub]))
        result["max_abs_independent_log50_diff"]=max(abs(r["log50_energy"]-r["log50"]) for r in sub)
        result["median_abs_author_median_difference_mev"]=1000*float(np.median([abs(r["author_em50"]-r["calc_em50"]) for r in sub if r["author_em50"]]))
        width_names = ("direct_nm","direct_ev",*MODELS)
        k = int(np.ceil(len(sub)/10))
        narrow=[]
        for name in width_names:
            cutoff=sorted(r[name] for r in sub)[k-1]
            narrow.append({(r["cn"],r["nn"]) for r in sub if r[name]<=cutoff})
        stable=set.intersection(*narrow)
        result["common_narrow"]=sorted(stable)
        columns=["cn","nn","peak",*width_names,"log50"]
        with (OUT/"common-narrow.tsv").open("w") as f:
            writer=csv.DictWriter(f,columns,extrasaction="ignore",delimiter="\t")
            writer.writeheader()
            writer.writerows(sorted((r for r in sub if (r["cn"],r["nn"]) in stable),key=lambda r:r["direct_nm"]))
    return result


def shoulder_predictions(data, curves, target, templates, window):
    delta,y = curves[target]
    w=delta+data[target]["peak_nm"]
    valid=(w>=410)&(w<=590)
    w,y=w[valid],y[valid]
    shoulder=(w>=window[0])&(w<=window[1])
    train=~shoulder
    rmse=lambda r: float(np.sqrt(np.mean(r**2)))
    result={}
    for name in NAMES:
        _, pred=fit_band(name,w,y,train)
        result[name]=dict(train=rmse((pred-y)[train]),shoulder=rmse((pred-y)[shoulder]))
    for name in templates:
        rel,signal=curves[name]
        x=rel+data[name]["peak_nm"]
        def predict(params):
            scale,shift=params
            return scale*np.interp(w-shift,x,signal)
        fits=[least_squares(lambda p:(predict(p)-y)[train],[1,s],bounds=([.5,-9],[1.5,9]))
              for s in (-5.,0.,5.)]
        best=min((f for f in fits if f.success),key=lambda f:f.cost)
        residual=predict(best.x)-y
        result[name]=dict(scale=best.x[0],shift_nm=best.x[1],train=rmse(residual[train]),
                          shoulder=rmse(residual[shoulder]),mean_underprediction=-np.mean(residual[shoulder]))
    return result


def matched_device():
    assert hashlib.sha256(PDF.read_bytes()).hexdigest()==ASSET
    # PDF pages and trace/tick path indices for Figures 4c, 5b and 6b.
    panels = {"PL PMMA 300 K":(4,70,61,57,66,62), "EL TADF-D2":(5,106,75,70,92,87),
              "EL PSF-D3":(6,37,6,1,23,18), "PL M":(4,17,9,5,14,10),
              "EL TADF-D1":(5,107,75,70,92,87)}
    data, curves = {}, {}
    with pymupdf.open(PDF) as doc:
        for label,(page,trace,left,right,zero,one) in panels.items():
            paths=doc[page].get_drawings()
            items=paths[trace]["items"]
            px,py=np.array([items[0][1],*(v[-1] for v in items)]).T
            x0,x1=paths[left]["rect"].x0,paths[right]["rect"].x0
            y0,y1=paths[zero]["rect"].y0,paths[one]["rect"].y0
            w=400+200*(px-x0)/(x1-x0)
            valid=(w>=400)&(w<=600)
            w,y=w[valid],((py-y0)/(y1-y0))[valid]
            assert np.all(np.diff(w)>0)
            y/=y.max()
            peak=w[y.argmax()]
            lo,hi=halfpoints(w,y)
            rel=w-peak
            curves[label]=(rel,y)
            def band_mean(a,b):
                grid=np.unique(np.r_[a,rel[(rel>a)&(rel<b)],b])
                return np.trapezoid(np.interp(grid,rel,y),grid)/(b-a)
            data[label]=dict(peak_nm=peak,width_nm=hi-lo,shoulder=band_mean(19,43),
                             alignment=[band_mean(19+v,43+v) for v in (-1,1)])
    fig,axes=plt.subplots(1,2,figsize=(9.2,3.7),layout="constrained",sharey=True)
    groups=(("ν-DABNA-M-B-Mes",("PL PMMA 300 K","EL TADF-D2","EL PSF-D3")),
            ("ν-DABNA-M",("PL M","EL TADF-D1")))
    for ax,(title,labels) in zip(axes,groups):
        for label in labels:
            ax.plot(*curves[label],label=label if label!="PL M" else "PL PMMA 300 K")
        ax.axvspan(19,43,alpha=.13,color="grey")
        ax.set(xlim=(-30,70),xlabel="Wavelength relative to peak (nm)",title=title)
        ax.legend(frameon=False)
    axes[0].set_ylabel("Peak-normalized intensity")
    fig.savefig(OUT/"matched-oled.png",dpi=180)
    plt.close(fig)
    tests = {"PSF-D3":shoulder_predictions(data,curves,"EL PSF-D3",("PL PMMA 300 K","EL TADF-D2"),(486,510)),
             "TADF-D1":shoulder_predictions(data,curves,"EL TADF-D1",("PL M",),(496,520))}
    return data,tests


if __name__=="__main__":
    rows,groups=analyse_ir()
    results=summary(rows,groups)
    results["device"],results["template_test"]=matched_device()
    (OUT/"results.json").write_text(json.dumps(results,indent=2)+"\n")
