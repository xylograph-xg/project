"""Recover the positive DCM branch and a conservative PL ribbon from Bangsund Fig. 3."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json

import numpy as np
import pymupdf

from . import RUN

OUT = RUN.parent / "quench-voltage"
ZOOM = 12


def midpoint(path, coordinate):
    rect = path["rect"]
    if coordinate == "x":
        return (rect.x0+rect.x1)/2
    return (rect.y0+rect.y1)/2


def render_paths(paths, crop):
    """Keep only selected vector fills, with all other series, markers and axes removed."""
    with pymupdf.open() as doc:
        page = doc.new_page(width=595, height=760)
        for path in paths:
            shape = page.new_shape()
            for op, *values in path["items"]:
                if op == "l":
                    shape.draw_line(*values)
                elif op == "c":
                    shape.draw_bezier(*values)
                elif op == "re":
                    shape.draw_rect(values[0])
                else:
                    raise ValueError(op)
            shape.finish(color=None, fill=(0,0,0), even_odd=bool(path.get("even_odd")))
            shape.commit()
        pix = page.get_pixmap(matrix=pymupdf.Matrix(ZOOM,ZOOM), clip=crop, colorspace=pymupdf.csGRAY)
        array = np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width)
        return array < 248, pix.x, pix.y


def runs(indices, bridge):
    return np.split(indices, np.flatnonzero(np.diff(indices)>bridge)+1)


def extract():
    pdf = RUN / "Bangsund.pdf"
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != "89cc1187fcb7db991d385da5220908a17f5dfae24ff65894c63f7c971b6eb5d6":
        raise ValueError("Figure version changed")
    with pymupdf.open(pdf) as doc:
        page = doc[3]
        drawing = page.get_drawings()
        extended = page.get_drawings(extended=True)
        page.get_pixmap(matrix=pymupdf.Matrix(3,3),clip=pymupdf.Rect(290,400,444,619)).save(OUT/"figure3.png")
    zero_x = midpoint(drawing[777],"x")
    x_per_v = (midpoint(drawing[783],"x")-midpoint(drawing[774],"x"))/6
    current_zero = midpoint(drawing[739],"y")
    y_per_current = (midpoint(drawing[735],"y")-midpoint(drawing[744],"y"))/90
    pl_one = midpoint(drawing[823],"y")
    y_per_pl = (midpoint(drawing[808],"y")-pl_one)/.3
    # The 25 C DCM trace is a rectangle inside a vector clipping path.
    idx = next(i for i,v in enumerate(extended) if v.get("seqno")==drawing[762]["seqno"])
    trace = extended[idx-1]
    assert trace["type"]=="clip" and len(trace["items"])==1603
    mask, x0, y0 = render_paths([trace],pymupdf.Rect(324,401,390,456))
    voltage = (np.arange(mask.shape[1])+x0+.5)/ZOOM
    voltage = (voltage-zero_x)/x_per_v
    current = []
    for col,v in enumerate(voltage):
        if not -2.3<v<2.46:
            continue
        rows = np.flatnonzero(mask[:,col])
        if not len(rows):
            raise ValueError(f"Missing current at {v}")
        # Quantization plus the complete vertical spread of the printed trace.
        bounds = (current_zero-(y0+np.array([rows[-1]+1,rows[0]]))/ZOOM)/y_per_current
        current.append([float(v), *bounds.tolist()])
    # Transparent ribbons were flattened together by the publisher. Where bands overlap,
    # retain the full connected shaded component containing the 25 C marker.
    bands = drawing[841:955]
    mask,x0,y0 = render_paths(bands,pymupdf.Rect(295,509,443,618))
    pl = []
    for index in range(955,1064,2):
        mark = drawing[index]
        xc,yc = midpoint(mark,"x"),midpoint(mark,"y")
        v = (xc-zero_x)/x_per_v
        if not -2.21<v<2.21:
            continue
        assert mark["fill"][0]>.97 and len(mark["items"])==8
        col = round(xc*ZOOM-x0-.5)
        candidates = runs(np.flatnonzero(mask[:,col-1:col+2].any(axis=1)), 5)
        hit = [part for part in candidates if len(part) and part[0]-2<=yc*ZOOM-y0<=part[-1]+2]
        if v < -.59:
            # Early ribbons overlap other preparations and portions reach the plot edge.
            # Retain the lower visible envelope only; an upper endpoint is unknown.
            occupied = np.concatenate([part for part in candidates if len(part)])
            bottom = (y0+occupied[-1]+1)/ZOOM
            lower = min(1+(pl_one-bottom)/y_per_pl, 1+(pl_one-yc)/y_per_pl)
            upper = None
        else:
            if len(hit)!=1:
                raise ValueError(f"Cannot associate marker at {v} with a shaded component")
            part, = hit
            ylim = (y0+np.array([part[-1]+1,part[0]]))/ZOOM
            lower, upper = 1+(pl_one-ylim)/y_per_pl
            if ylim[1]<510.5:
                upper = None
        pl.append(dict(V=round(v,3),pl=1+(pl_one-yc)/y_per_pl,low=lower,
                       high=upper,unresolved_upper=upper is None))
    return dict(page=4,temperature_C=25,units=dict(V="V",current="nA/cm2",PL="normalized"),
                current=current,pl=pl)

if __name__ == "__main__":
    result=extract()
    (OUT/"voltage-traces.json").write_text(json.dumps(result,indent=2)+"\n")
    print(len(result["current"]),result["pl"])
