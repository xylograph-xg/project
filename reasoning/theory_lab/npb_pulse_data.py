"""Read every Fig. 6.11 marker; retain original drawing order and graphic extents."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
import hashlib
import pymupdf
from theory_lab.npb_peak_order import PDF, SHA, extract

from research_paths import RESEARCH
RUN = RESEARCH / "exciton-return-disorder"


def markers():
    assert hashlib.sha256(PDF.read_bytes()).hexdigest()==SHA
    with pymupdf.open(PDF) as paper:
        page=paper[91]
        ticks=extract(page)
        xs,ys=ticks['x_ticks_pt'],ticks['y_ticks_pt']
        output=[]
        for idx, shape in enumerate(page.get_drawings()):
            if shape['type']!='fs':
                continue
            parts=len(shape['items'])
            temp={1:12,4:30,3:60,10:85}.get(parts)
            if temp is None:
                continue
            box=shape['rect']
            x,y=(box.x0+box.x1)/2, (box.y0+box.y1)/2
            if 290<x<293 and 223<y<267:  # four legend glyphs, apart from data points
                continue
            if not (265<x<435 and 144<y<293):
                continue
            if shape['fill']!=((0.,)*3 if temp in (12,85) else (1.,)*3):
                raise ValueError('unrecognized marker fill')
            t=100*10**((x-xs[2])*2/(xs[2]-xs[0]))
            e=2320-(y-ys[0])*80/(ys[2]-ys[0])
            output.append(dict(temp=temp, t_ms=t, peak_meV=e, draw=idx))
    return output


if __name__=='__main__':
    data=markers()
    (RUN/'npb-peaks.json').write_text(json.dumps(data,indent=2)+'\n')
    print({t:sum(r['temp']==t for r in data) for t in (12,30,60,85)})
