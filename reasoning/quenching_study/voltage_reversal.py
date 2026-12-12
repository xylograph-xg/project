"""Recover the return sweep and test whether charge-ratio conclusions survive reversal averaging."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import numpy as np
import pymupdf

from .electrode import OUT, VOLTAGE
from .voltage_extract import RUN, ZOOM, midpoint, render_paths
from .voltage_test import area


def main():
    with pymupdf.open(RUN/"Bangsund.pdf") as pdf:
        page=pdf[3]
        paths=page.get_drawings()
        extended=page.get_drawings(extended=True)
    index=next(i for i,p in enumerate(extended) if p.get("seqno")==paths[762]["seqno"])
    trace=extended[index-1]
    pos_x=midpoint(paths[777],"x")
    scale_x=(midpoint(paths[783],"x")-midpoint(paths[774],"x"))/6
    zero=midpoint(paths[739],"y")
    scale_y=(midpoint(paths[735],"y")-midpoint(paths[744],"y"))/90
    mask,x0,y0=render_paths([trace],pymupdf.Rect(324,457,390,505))
    values=[]
    for col in range(mask.shape[1]):
        v=((x0+col+.5)/ZOOM-pos_x)/scale_x
        if not -2.3<v<2.46:
            continue
        yy=np.flatnonzero(mask[:,col])
        if not len(yy):
            raise ValueError(f"No return branch at {v}")
        bounds=(zero-(y0+np.array([yy[-1]+1,yy[0]]))/ZOOM)/scale_y
        assert max(bounds)<0
        values.append([v,*bounds])
    back=np.array(values)
    forward=np.array(json.loads((VOLTAGE/"voltage-traces.json").read_bytes())["current"])
    np.testing.assert_allclose(back[:,0],forward[:,0])
    diff=np.c_[back[:,0],(forward[:,1:]-back[:,[2,1]])/2]
    symmetric=np.c_[back[:,0],(forward[:,1:]+back[:,1:])/2]
    geometry=json.loads((OUT/"electrode.json").read_bytes())
    bound=geometry["two_window_bound"]["allowed_ratio"]
    results={}
    return_amplitude=np.column_stack((back[:,0],-back[:,2],-back[:,1]))
    branches=(("forward",forward),("return_amplitude",return_amplitude),
              ("antisymmetric",diff),("symmetric",symmetric))
    for label,curve in branches:
        obs=[(area(curve,a,b)/(b-a)).tolist() for a,b in [(-2.2,-1.8),(-.4,0),(1.8,2.2)]]
        ratio=obs[-1][0]/obs[0][1] if label!="symmetric" else None
        starts=np.arange(-1.7,1.801,.01)
        first=next((round(float(a),2) for a in starts if area(curve,a,a+.4)[0]/.4>bound*obs[0][1]),None)
        results[label]=dict(windows=obs,ratio_lower=ratio,
                            earliest_later_window=None if first is None or ratio is None else [first,first+.4])
    return dict(return_trace=values,geometry_bound=bound,results=results)

if __name__=="__main__":
    result=main()
    (OUT/"sweep-reversal.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result["results"])
