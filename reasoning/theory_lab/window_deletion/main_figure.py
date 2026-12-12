"""Audit the delayed PL traces shown in Stuart et al. main Fig. 5 against SI S2."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import io
import json
import numpy as np
import pymupdf
from PIL import Image
from theory_lab.window_deletion.channel_audit import RUN
from theory_lab.window_deletion.rate_intervals import EDGES,CENTRES,names
from theory_lab.cross_material_kinetics.window import lifetime
from theory_lab.window_deletion.window_bounds import box_rates


def scan(im,x10,x100,top,zero):
    a=im.astype(int)
    color=(a[:,:,2]-a[:,:,0]>40)&(a[:,:,2]-a[:,:,1]>40)
    pos=[];heights=[]
    for x in range(int(x10)-4,int(x100)+5):
        y=np.where(color[top:int(zero)+1,x])[0]+top
        if len(y):
            pos.append(x)
            heights.append([zero-y.max(),zero-np.median(y),zero-y.min()])
    pos=np.array(pos);heights=np.array(heights)
    tt=EDGES[:-1,None]+(np.arange(1000)+.5)*5/1000
    xx=x10+(x100-x10)*np.log10(tt/10)
    curves=np.array([np.interp(xx,pos,y).mean(axis=1) for y in heights.T])
    low,mid,high=curves
    k=box_rates(np.maximum(0,low),high,EDGES)
    return dict(mid_us=lifetime(mid,CENTRES),mid_gates_in_pixel_height=mid.tolist(),
                ink_extrema_us=[1/k[1],1/k[0]] if k is not None and k[0]>0 else None,
                valid_columns=len(pos),largest_gap_in_columns=int(np.diff(pos).max()),
                calibration=dict(x10us=x10,x100us=x100,y0=zero),
                last_to_first=mid[-1]/mid[0])


if __name__=="__main__":
    pdf=pymupdf.open(RUN/"oqao-main.pdf")
    image_obj=pdf[6].get_images()[0][0]
    im=np.array(Image.open(io.BytesIO(pdf.extract_image(image_obj)["image"])).convert("RGB"))
    assert im.shape==(1347,2003,3)
    panels=[(697.5,854.5,4,543.6),(1711.5,1871.5,4,543.6),
            (697.5,854.5,655,1194.6),(1717.5,1874.5,655,1194.6)]
    all_results={n:scan(im,*params) for n,params in zip(names,panels)}
    (RUN/"oqao-figure5.json").write_text(json.dumps(all_results,indent=2)+"\n")
    for name,o in all_results.items():print(name,o["mid_us"],o["ink_extrema_us"],o["last_to_first"])
