"""Compare measured early-triplet TA, plotted TA fit and independent PL mode."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import numpy as np
import pymupdf
from theory_lab.window_deletion.channel_audit import PREVIOUS, RUN
from theory_lab.cross_material_kinetics.oqao import names
from theory_lab.cross_material_kinetics.window import lifetime

EDGES=np.arange(10.,101.,5.)
CENTRES=(EDGES[1:]+EDGES[:-1])/2


def curve(draw,base,index):
    line=draw[base+index]
    pts=np.array([x[1] for x in line["items"]]+[line["items"][-1][2]])
    ten=draw[base+7]["rect"].x0
    hundred=draw[base+8]["rect"].x0
    t=10*10**((pts[:,0]-ten)/(hundred-ten))  # logarithmic portion: 10^4 ns = 10 us
    zero=draw[base+9]["rect"].y0
    unit=zero-draw[base+14]["rect"].y0
    return t,(zero-pts[:,1])/unit


def summarize(t,y):
    pts=EDGES[:-1,None]+(np.arange(1000)+.5)*5/1000
    lin=np.interp(pts,t,y).mean(axis=1)
    log=np.interp(np.log(pts),np.log(t),y).mean(axis=1)
    select=(t>=10)&(t<100)
    return dict(native_us=t[select].tolist(),native_y=y[select].tolist(),bins=log.tolist(),
                fit_us=lifetime(log,CENTRES) if min(log)>0 else None,
                linear_time_interpolation_us=lifetime(lin,CENTRES) if min(lin)>0 else None)


def main():
    pdf=pymupdf.open(PREVIOUS.parent.parent/"triplet-identifiability/OQAO-SI.pdf")
    ds=pdf[30].get_drawings()
    pl=json.loads((PREVIOUS/"oqao.json").read_text())
    out=[]
    for i,(name,p) in enumerate(zip(names,pl)):
        exp=summarize(*curve(ds,62*i,19))
        fit=summarize(*curve(ds,62*i,16))
        t=np.array(exp["native_us"]);v=np.asarray(exp["native_y"])
        optical=np.interp(t,CENTRES,p["measured_bins"])
        result=dict(sample=name,TA_measured_early=exp,TA_plotted_fit_early=fit,
                    PL_measured_us=p["measured_fit_us"],PL_model_us=p["optical"]["core_full"]["fit_us"],
                    same_time_last_to_first=dict(times_us=[t[0],t[-1]],TA=v[-1]/v[0],PL=optical[-1]/optical[0]))
        out.append(result)
        print(name,exp['fit_us'],fit["fit_us"],result["same_time_last_to_first"])
    (RUN/"ta-shape.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    main()
