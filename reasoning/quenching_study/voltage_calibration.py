"""Quantify which parts of the voltage-to-effective-charge calibration control the test."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
import pymupdf
from scipy.optimize import brentq

from .voltage_extract import OUT, RUN, ZOOM, midpoint, render_paths
from .voltage_test import area, robust_triple


def reverse_current():
    with pymupdf.open(RUN/"Bangsund.pdf") as doc:
        page=doc[3]
        paths=page.get_drawings()
        extended=page.get_drawings(extended=True)
    cut=next(i for i,p in enumerate(extended) if p.get("seqno")==paths[762]["seqno"])
    trace=extended[cut-1]
    x0=midpoint(paths[777],"x")
    xv=(midpoint(paths[783],"x")-midpoint(paths[774],"x"))/6
    y0=midpoint(paths[739],"y")
    yj=(midpoint(paths[735],"y")-midpoint(paths[744],"y"))/90
    bitmap,xmin,ymin=render_paths([trace],pymupdf.Rect(299,413,324,456))
    rows=[]
    for x in range(bitmap.shape[1]):
        v=((xmin+x+.5)/ZOOM-x0)/xv
        if not -4.<v< -2.5:
            continue
        yy=np.flatnonzero(bitmap[:,x])
        if len(yy):
            bounds=(y0-(ymin+np.array([yy[-1]+1,yy[0]]))/ZOOM)/yj
            rows.append([v,*bounds])
    data=np.array(rows)
    return [dict(volts=[a,b],current_nA_cm2=(area(data,a,b)/(b-a)).tolist())
            for a,b in ((-3.95,-3.55),(-3.8,-3.3),(-3.5,-3.),(-3.,-2.6))]


def required_scale(t,tstar):
    if not 0<tstar<1:
        raise ValueError("Dose fraction threshold outside interpolated interval")
    return t*(1-tstar)/((1-t)*tstar)


def main():
    data=json.loads((OUT/"voltage-traces.json").read_bytes())
    curr=np.array(data["current"])
    triple=[next(x for x in data["pl"] if x["V"]==v) for v in (-2.2,-.2,2.2)]
    results=[]
    for base in (0,20,30):
        r=robust_triple(curr,triple,base)
        tlo,thi=r["t_interval"]
        for case,pl in (("center",[x["pl"] for x in triple]),
                        ("upper_1",[1,triple[1]["low"],triple[2]["high"]]),
                        ("upper_1.01",[1.01,triple[1]["low"],triple[2]["high"]])):
            a,b,c=np.log(pl)
            tstar=(a-b)/(a-c)
            results.append(dict(base=base,case=case,tstar=tstar,
                                mid_ratio=required_scale(r["t"],tstar),
                                interval=[required_scale(t,tstar) for t in (tlo,thi)]))
    cuts={key:brentq(lambda base:robust_triple(curr,triple,base)[key],0,35)
          for key in ("ribbon_unit","ribbon_101")}
    # A piecewise-exponential PL has straight log PL on the corrected incremental charge.
    return dict(required_relative_late_charge_yield=results,baseline_crossover_nA_cm2=cuts,
                reverse_side_average_current=reverse_current(),
                sweep_1Vs_sampled_charge_1e12cm2=area(curr,-2.2,2.2).mean()/160.2176634)

if __name__=="__main__":
    out=main()
    (OUT/"charge-calibration.json").write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps(out,indent=1))
