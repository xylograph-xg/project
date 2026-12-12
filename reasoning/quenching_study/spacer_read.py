"""Read Fig. 2d markers in native raster coordinates; keep printed SD and center errors separate."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json

import numpy as np
import pymupdf
from PIL import Image

from . import RUN

OUT = RUN.parent / "quench-spacer"
# Coordinates relative to the checked inset crop. Each list follows increasing current.
# Triangles are centered at the centroid; their base row and 1/3 height give the center.
YS = [[133,89,65], [200.5,145.5,110.], [286.5,223,182],
      [368.5,319.5,271.5], [408.5,374.5,318.]]
# Outer windows containing the reported one-SD caps. Shared/overprinted caps enclosed together.
CAPS = [[(116,151),(47,107),(47,107)], [(179,225),(124,168),(87,134)],
        [(271,302),(208,238),(166,198)], [(340,406),(287,359),(244,306)],
        [(358,464),(313,422),(283,370)]]
COLORS = [[144,188,104],[118,172,70],[91,156,36],[65,131,43],[38,106,49]]

def main(image_path=None):
    pdf=OUT/'Yang-PRX.pdf'
    if hashlib.sha256(pdf.read_bytes()).hexdigest()!='2f0db757dff940822ee719ab140c292213f1cac7b82631dcb1883e492e2b919f':
        raise ValueError("Figure changed")
    with pymupdf.open(pdf) as doc:
        pix=pymupdf.Pixmap(doc,doc[4].get_images()[0][0])
        assert (pix.width,pix.height)==(2903,2190)
        rgb=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
    image=rgb.crop((1795,746,2875,1248))
    if image_path is not None:
        image.save(image_path)
    pixels=np.asarray(image,dtype=float)
    # Tick centers for 1 and 0.01; the center tick at 0.1 is y=250, within one pixel.
    def loss(y):
        return 10**(-2*(y-14.5)/(485.5-14.5))
    data=[]
    for L,(x,color) in enumerate(zip([41,245,448,652,856],COLORS)):
        for i,(y,(top,bottom)) in enumerate(zip(YS[L],CAPS[L])):
            local=pixels[round(y)-3:round(y)+4,x-4:x+5]
            assert (np.max(abs(local-color),axis=2)<20).any()
            # Allow 3 native pixels for glyph-center assignment (larger for overlapping triangles).
            read=4 if L>=3 else 3
            data.append(dict(L=L,J=[.1,1,10][i],pixel=[x,y],loss=loss(y),
                             center_interval=[loss(y+read),loss(y-read)],
                             sd_outer=[loss(bottom),loss(top)]))
    return data
if __name__=='__main__':
    print(json.dumps(main(), indent=2))
