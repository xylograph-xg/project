"""Repeat the same two post-injection windows on the other printed deposition groups."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json

import numpy as np
import pymupdf

from .electrode import OUT,VOLTAGE
from .voltage_extract import RUN,ZOOM,midpoint,render_paths
from .voltage_test import area


def main():
    supp=OUT/"abb2659_SM.pdf"
    if hashlib.sha256(supp.read_bytes()).hexdigest()!="40d6c99a974590e1732adb236866cb761d3c79a940e41485cda3fddd67b88e9a":
        raise ValueError("Supplement changed")
    with pymupdf.open(RUN/"Bangsund.pdf") as doc:
        page=doc[3]
        paths=page.get_drawings()
    zero_x,zero_y=midpoint(paths[777],"x"),midpoint(paths[739],"y")
    xv=(midpoint(paths[783],"x")-midpoint(paths[774],"x"))/6
    yj=(midpoint(paths[735],"y")-midpoint(paths[744],"y"))/90
    forward25=np.array(json.loads((VOLTAGE/"voltage-traces.json").read_bytes())["current"])
    back25=np.array(json.loads((OUT/"sweep-reversal.json").read_bytes())["return_trace"])
    def read(path,upper):
        crop=pymupdf.Rect(362,402 if upper else 457,387,456 if upper else 505)
        mask,x0,y0=render_paths([path],crop)
        out=[]
        for col in range(mask.shape[1]):
            v=((x0+col+.5)/ZOOM-zero_x)/xv
            if not .53<v<2.27:
                continue
            rows=np.flatnonzero(mask[:,col])
            if not len(rows):
                raise ValueError(f"Missing printed curve at {v}")
            bounds=(zero_y-(y0+np.array([rows[-1]+1,rows[0]]))/ZOOM)/yj
            out.append([v,*bounds])
        return np.array(out)
    groups=[]
    for t,thickness,path in ((25,58.7,None),(47,61.6,paths[763]),(61,60.2,paths[764])):
        forward,back=(forward25,back25) if path is None else (read(path,True),read(path,False))
        back=np.c_[back[:,0],-back[:,2],-back[:,1]]
        np.testing.assert_allclose(forward[:,0],back[:,0])
        rows=[]
        for label,curve in (("forward",forward),("return",back),("antisymmetric",(forward+back)/2)):
            earlier=area(curve,.6,1.)/.4
            later=area(curve,1.8,2.2)/.4
            rows.append(dict(branch=label,earlier=earlier.tolist(),later=later.tolist(),
                             ratio=[later[0]/earlier[1],later[1]/earlier[0]]))
        groups.append(dict(temp=t,etl=thickness,geometry=[1+10/(thickness+1),1+10/(thickness-1)],
                           windows=rows))
    return groups

if __name__=="__main__":
    result=main()
    (OUT/"post-injection-replication.json").write_text(json.dumps(result,indent=2)+"\n")
    for r in result:
        print(r["temp"],r["geometry"],[(v["branch"],v["ratio"]) for v in r["windows"]])
