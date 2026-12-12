"""Compare the same paper's delayed-PL panels on consistent physical axes."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import io
import json
import numpy as np
import pymupdf
from PIL import Image
from scipy.optimize import lsq_linear
from theory_lab.window_deletion.channel_audit import RUN,PREVIOUS
from theory_lab.window_deletion.rate_intervals import EDGES,CENTRES,names
from theory_lab.cross_material_kinetics.window import lifetime


def main():
    d=pymupdf.open(RUN/"oqao-main.pdf")
    image=Image.open(io.BytesIO(d.extract_image(d[2].get_images()[0][0])["image"])).convert("RGB")
    a=np.array(image).astype(int)
    x0,x300=1136.5,1925.5
    y0,decade=944.5,87.2
    f5=json.loads((RUN/"oqao-figure5.json").read_text())
    si=json.loads((PREVIOUS/"oqao.json").read_text())
    out={}
    for name,o,col in zip(names,si,[(255,0,0),(255,165,0),(0,128,0),(0,0,255)]):
        mask=np.linalg.norm(a-np.array(col),axis=-1)<40
        grid=[];level=[]
        for x in range(1160,1404):
            yy=np.where(mask[810:1177,x])[0]+810
            if len(yy):
                grid.append((x-x0)*300/(x300-x0))
                level.append(10**((y0-np.median(yy))/decade))
        ts=EDGES[:-1,None]+(np.arange(1000)+.5)*5/1000
        f2=np.interp(ts,grid,level).mean(axis=1)
        si_bins=np.array(o["measured_bins"])
        f5_bins=np.array(f5[name]["mid_gates_in_pixel_height"])
        norm=lambda y:y/y[0]
        A=np.c_[norm(si_bins),np.ones(18)]
        # Allow an affine transformation only to diagnose what common gain cannot absorb.
        scale,bg=np.linalg.lstsq(A,norm(f5_bins),rcond=None)[0]
        alt=lsq_linear(A,norm(f5_bins),bounds=(0,np.inf))
        out[name]=dict(fig2d_us=lifetime(f2,CENTRES),number_visible_columns=len(grid),
                       max_occluded_gap_us=max(np.diff(grid)),fig2d_bins=f2.tolist(),
                       fig5_us=f5[name]["mid_us"],SI_us=o["measured_fit_us"],
                       SI_last_to_first=si_bins[-1]/si_bins[0],fig2d_last_to_first=f2[-1]/f2[0],
                       fig5_last_to_first=f5_bins[-1]/f5_bins[0],
                       fit_fig5_to_SI_after_first_gate_norm=dict(gain=scale,offset=bg,
                           max_abs_residual=max(abs(A@[scale,bg]-norm(f5_bins))),
                           nonnegative_offset_solution=alt.x.tolist()))
        print(name,out[name]["fig2d_us"],o["measured_fit_us"],f5[name]["mid_us"],max(np.diff(grid)))
    (RUN/"figure-consistency.json").write_text(json.dumps(out,indent=2)+"\n")


if __name__=="__main__":
    main()
