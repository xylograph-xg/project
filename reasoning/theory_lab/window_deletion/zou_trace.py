"""Estimate the pre-registered DQAO window from the original S33 raster."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import io
import json
import numpy as np
import pymupdf
from PIL import Image
from theory_lab.window_deletion.channel_audit import RUN
from theory_lab.cross_material_kinetics.window import lifetime


def extract():
    doc = pymupdf.open(RUN/"zou-supp.pdf")
    color, mask, *_ = doc[24].get_images()[0]
    base = Image.open(io.BytesIO(doc.extract_image(color)["image"])).convert("RGB")
    alpha = np.array(Image.open(io.BytesIO(doc.extract_image(mask)["image"])).convert("L"))
    pixels = np.array(base).astype(int)
    blue = (pixels[:,:,2] > pixels[:,:,:2].max(axis=2)+30) & (alpha>120)
    # Figure S33 shows x=114,333,551 for 0,1000,2000 us and y=408..57 for 5 decades.
    scale = 2000 / (551 - 114)
    yscale = (408-57)/5
    xs, samples = [], []
    for x in range(160,190):
        yy = np.where(blue[:408,x])[0]
        if yy.size:
            xs.append(x)
            samples.append([yy.min(),np.median(yy),yy.max()])
    samples = np.array(samples)
    bounds = np.arange(10.,101.,5.)
    centres=(bounds[:-1]+bounds[1:])/2
    cases=[]
    for peak in np.arange(158.,160.01,.25):
        # Sample across each box, interpolate log heights between the plotted pixel columns.
        pts = peak + (bounds[:-1,None] + (np.arange(200)+.5)*5/200)/scale
        cases_mid=[]
        for v in range(3):
            level=np.interp(pts,xs,samples[:,v])
            cases_mid.append(np.mean(10**((408-level)/yscale),axis=1))
        lo,mid,hi=cases_mid[2],cases_mid[1],cases_mid[0]
        weight = (centres-centres.mean()) / sum((centres-centres.mean())**2)
        low_k=np.minimum(-weight*np.log(lo),-weight*np.log(hi)).sum()
        high_k=np.maximum(-weight*np.log(lo),-weight*np.log(hi)).sum()
        cases.append(dict(pulse_column=peak,mid_us=lifetime(mid,centres),
                          line_thickness_envelope_us=[1/high_k,1/low_k], bins=mid.tolist()))
    return dict(native_size=list(base.size),us_per_pixel=scale, pixels_per_bin=5/scale,
                missing_columns=[x for x in range(160,190) if x not in xs],
                assumptions="log-linear interpolation of the visible blue stroke. Early blue overlaps red/green; pixel edge and pulse ranges are sensitivity tests, not statistical confidence intervals.",
                reference_pulse_column=159., scenarios=cases)


if __name__=="__main__":
    data=extract()
    (RUN/"zou-observation.json").write_text(json.dumps(data,indent=2)+"\n")
    for row in data["scenarios"][::4]:
        print(row["pulse_column"],row["mid_us"],row["line_thickness_envelope_us"])
