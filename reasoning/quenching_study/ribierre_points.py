"""Read open markers and independently read normalized PL curves in Ribierre et al. (2016)."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import hashlib
import json

import numpy as np
import pymupdf
from PIL import Image, ImageDraw
from scipy import ndimage

from . import RUN as PUMP_RUN

OUT = PUMP_RUN.parent / "quench-lateral/same-film"
PAPER_SHA = "4be0afbd537e2b0fbbdb4634c2b9bc2d8f53c70bb04dcc0ca31fc93e1d2d0b22"
X0, X3 = 92.6, 462.5
Y1, DECADE = 392., 134.


def native_figure(doc, page, index):
    ref = doc[page].get_images()[index][0]
    pix = pymupdf.Pixmap(doc,ref)
    return Image.frombytes("L",(pix.width,pix.height),pix.samples)


def hollow_centres(image, threshold):
    dark = image[387:549,130:449] < threshold
    cavities = ndimage.binary_fill_holes(dark) & ~dark
    labels, _ = ndimage.label(cavities)
    result = [[],[]]  # 5 nm squares, 8 nm open circles
    for ident, rect in enumerate(ndimage.find_objects(labels),1):
        height,width = [s.stop-s.start for s in rect]
        patch = labels[rect] == ident
        area = np.count_nonzero(patch)
        if not (2<=area<=24 and max(height,width)<=6):
            continue
        y,x = ndimage.center_of_mass(patch)
        x += rect[1].start+130
        y += rect[0].start+387
        t = (x-X0)*3/(X3-X0)
        if not .40<=t<=2.80 or (305<x<389 and y<417) or (339<x<425 and y>527):
            continue
        # A broad separator in the white gap. Identify shape families only in their own lanes.
        which = int(y < 399+.30*(x-X0))
        if which==1 and not (395+.11*(x-X0)-11 < y < 401+.20*(x-X0)+10):
            continue
        if which==0 and not (398+.35*(x-X0)-10 < y < 411+.43*(x-X0)+12):
            continue
        result[which].append((x,y,area))
    return [np.array(sorted(c)) for c in result]


def bins_from_holes(image, threshold):
    centres = hollow_centres(image,threshold)
    rows=[]
    for length,symbols in zip((5,8),centres):
        times=(symbols[:,0]-X0)*3/(X3-X0)
        for t0 in np.arange(.4,2.79,.2):
            subset=symbols[(times>=t0)&(times<t0+.2)]
            if len(subset)<2:
                raise ValueError(f"Insufficient open symbols at thickness {length}, time {t0}")
            time=(np.median(subset[:,0])-X0)*3/(X3-X0)
            log_g=-np.log(10)*(np.median(subset[:,1])-Y1)/DECADE
            rows.append(dict(length_nm=length,time_us=time,log_g=log_g,n_holes=len(subset),
                             x_extent=[min(subset[:,0]),max(subset[:,0])],
                             y_extent=[min(subset[:,1]),max(subset[:,1])]))
    return rows,centres


def fig2_ratios(image):
    """Trace all three PL curves on the log axis in the same time column. No fitted lines."""
    rows=[]
    # Fig 2 left middle panel, x ticks 0, 0.5, 1, 1.5; y ticks 1, 0.1, 0.01.
    x0,x15=99.,470.
    decade=78.4
    mask=image<157
    mask[212:240,345:461]=False  # "180 nm" above the top trace
    mask[302:326,355:442]=False  # "5 nm" below the bottom trace
    for x in range(198,446):
        t=1.5*(x-x0)/(x15-x0)
        if not .4<=t<=1.4:
            continue
        # Exclude region of the thickness annotation and its arrow, plus lettering.
        # Three observed traces are the three ordered dark runs; reject ambiguous columns.
        if 247<=x<=313:
            continue
        idx=np.flatnonzero(mask[207:313,x])+207
        chunks=np.split(idx,np.flatnonzero(np.diff(idx)>1)+1)
        traces=[r for r in chunks if 1<=len(r)<=8]
        if len(traces)!=3 or min(np.diff([r.mean() for r in traces]))<4:
            continue
        ref,held,dev=[r.mean() for r in traces]
        rows.append([t,-np.log(10)*(dev-ref)/decade,-np.log(10)*(held-ref)/decade])
    if len(rows)<20:
        raise ValueError("Too few unambiguous three-trace columns")
    return rows


def main():
    pdf=OUT/"ribierre2016.pdf"
    if hashlib.sha256(pdf.read_bytes()).hexdigest()!=PAPER_SHA:
        raise ValueError("Publisher PDF has changed")
    with pymupdf.open(pdf) as doc:
        fig3=native_figure(doc,2,1)
        fig2=native_figure(doc,1,2)
    rgb=fig3.convert("RGB"); pen=ImageDraw.Draw(rgb)
    bins={}
    for threshold in (150,180,210):
        rows,points=bins_from_holes(np.asarray(fig3),threshold)
        bins[str(threshold)]=rows
        if threshold==180:
            for color,arr in zip(("#dd4532","#0877bb"),points):
                for x,y,_ in arr:
                    pen.ellipse((x-1,y-1,x+1,y+1),fill=color)
    rgb.crop((85,378,467,551)).resize((764,346),Image.Resampling.NEAREST).save(OUT/"fig3-markers-qa.png")
    result=dict(doi="10.1039/C5CP06584D",pdf_sha256=PAPER_SHA,fig3_digitized=bins,
                fig2_ratio_columns=fig2_ratios(np.asarray(fig2)))
    (OUT/"ribierre-points.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print([(k,sum(r["n_holes"] for r in v)) for k,v in bins.items()],
          "independent figure-2 columns",len(result["fig2_ratio_columns"]))

if __name__=="__main__":
    main()
