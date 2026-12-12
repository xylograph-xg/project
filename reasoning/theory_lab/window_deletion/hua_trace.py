"""Read vector centre-lines of Hua et al. Fig. 4d on their native drawing grid."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
import pymupdf
from theory_lab.window_deletion.channel_audit import RUN
from theory_lab.cross_material_kinetics.window import lifetime
from theory_lab.window_deletion.window_bounds import box_rates


def reconstruct(drawings,red):
    paths=[d for d in drawings[3663:4766] if (d["color"][0]>.5)==red]
    # Preserve samples with equal exported x coordinates and distinct counts.
    points=[]
    starts=[]
    for d in paths:
        for item in d["items"]:
            if item[0]=="qu":
                q=item[1]
                points.extend([q.ul,q.ur,q.lr,q.ll,q.ul])
                continue
            kind,a,b=item
            assert kind=="l"
            if not points or abs(points[-1]-a)>.001:
                starts.append(a.x)
                points.append(a)
            points.append(b)
    xy=np.array(points)
    x0=drawings[3655]["rect"].x0
    x1=drawings[3659]["rect"].x0
    # Axis tick labels 10^0...10^-5 are spaced by 18.99 PDF points.
    t=200*(xy[:,0]-x0)/(x1-x0)
    decade=(323.1268310546875-228.16165161132812)/5
    y=10**((drawings[3660]["rect"].y0-xy[:,1])/decade)
    xall=np.unique(xy[:,0])
    step=np.median(np.diff(xall)[np.diff(xall)<.04])
    groups=np.unique(t)
    means,lo,hi=[],[],[]
    discontinuity=np.array(starts)
    for u in groups:
        sel=t==u
        vals=y[sel]
        means.append(vals.mean())
        # A subpath break can hide log(0); conservatively include zero.
        has_gap=np.any(abs(discontinuity-xy[sel,0][0])<.035)
        lo.append(0. if has_gap else vals.min())
        hi.append(vals.max())
    edges=np.arange(10.,101.,5.)
    width=step*200/(x1-x0)
    def bins(vals):
        vals=np.asarray(vals)
        # Cover only the native x-cell support, treating unplotted spaces as zero.
        # Use midpoint boundaries for adjacent exported cells; distant cells leave gaps.
        a=groups - np.minimum(width/2,np.r_[width,np.diff(groups)]/2)
        b=groups + np.minimum(width/2,np.r_[np.diff(groups),width]/2)
        return np.array([np.maximum(0.,np.minimum(b,r)-np.maximum(a,l))@vals/(r-l)
                         for l,r in zip(edges,edges[1:])])
    mid,lower,upper=map(bins,[means,lo,hi])
    k=box_rates(lower,upper,edges)
    centred=np.array([y[(t>=a)&(t<b)].mean() for a,b in zip(edges,edges[1:])])
    return dict(native_x_step_us=width,columns=len(groups),bin_means=mid.tolist(),
                reconstructed_us=lifetime(mid,(edges[1:]+edges[:-1])/2),
                point_weighted_us=lifetime(centred,(edges[1:]+edges[:-1])/2),
                cell_extrema_interval_us=[1/k[1],1/k[0]] if k is not None and k[0]>0 else None,
                cell_rate_bounds_per_us=k.tolist() if k is not None else None,
                cell_low=lower.tolist(),cell_high=upper.tolist())


if __name__=="__main__":
    doc=pymupdf.open(RUN/"hua-preprint.pdf")
    ds=doc[11].get_drawings()
    out={name:reconstruct(ds,red) for name,red in [("BNOO",False),("BNSS",True)]}
    preds={row["sample"]:row["readouts"]["fluorescence"]["lifetime_us"] for row in
           json.loads((RUN/"hu-prediction.json").read_text())}
    hu={row["sample"]:row["observation"]["fit_us"] for row in
        json.loads((RUN/"hu-observations.json").read_text()) if row["matrix"]=="film"}
    for name,obs in out.items():
        vals=dict(preds[name],transfer_from_Hu_film=hu[name])
        obs["relative_pct"]={key:100*(val/obs["reconstructed_us"]-1) for key,val in vals.items()}
        print(name,obs["reconstructed_us"],obs["point_weighted_us"],obs["cell_extrema_interval_us"],obs["relative_pct"])
    out["solution"]="Fig.4c ends at 60 us; 10–100 us incomplete."
    (RUN/"hua-observations.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
