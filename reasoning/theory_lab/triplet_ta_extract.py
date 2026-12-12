"""Digitize the native RGB image and soft mask of Tsuchiya et al., Supplementary Fig. 10."""
import hashlib
import io
import json
from research_paths import RESEARCH

import numpy as np
import pymupdf
from PIL import Image


RUN = RESEARCH / "triplet-ta-spectra"
SOURCE = RESEARCH / "triplet-transfer-rates/Tsuchiya-2025-SI.pdf"
TIMES = [10, 20, 50, 100, 200, 500, 1000]
TRIPLES = [(10,50,200), (20,100,500), (50,200,1000)]
BANDS = [515, 545, 575, 605, 635, 660, 695, 730]
# Each panel has its own 550 and 700 nm ticks, zero-OD intercept, vertical
# pixels per milli-OD, plot interior, and column/range of the legend swatches.
PANELS = {
    "TOL250": (110.5, 281.3, 243.0, 125.0, (38,253), (355,68,196)),
    "TOL300": (533.5, 704.4, 233.4, 127.5, (40,254), (780,70,198)),
    "DCM250": (103.2, 274.2, 553.9, 37.2, (341,555), (350,370,518)),
    "DCM300": (529.6, 700.4, 551.7, 43.7, (337,552), (778,370,514)),
}


def native_image():
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    assert digest == json.loads((SOURCE.parent/"observations.json").read_bytes())["sha256"]
    with pymupdf.open(SOURCE) as doc:
        [(rgb, alpha, width, height, *_)] = doc[13].get_images()
        assert (width,height)==(1181,591)
        colors = Image.open(io.BytesIO(doc.extract_image(rgb)["image"])).convert("RGB")
        mask = Image.open(io.BytesIO(doc.extract_image(alpha)["image"])).convert("L")
    return Image.composite(colors, Image.new("RGB",colors.size,"white"), mask)


def color_centres(hue, chroma, legend):
    x, y0, y1 = legend
    rows = np.flatnonzero(chroma[y0:y1,x] > 45) + y0
    groups = np.split(rows,np.flatnonzero(np.diff(rows)>1)+1)
    assert len(groups)==10  # 1, 2, 5 ns followed by TIMES; grey pre-pulse is separate
    return [int(hue[g[np.argmax(chroma[g,x])],x]) for g in groups]


def digitize_panel(hue, chroma, calibration, hue_tolerance=5, minimum_chroma=45, half_band_nm=4):
    x550,x700,zero,scale,(top,bottom),legend = calibration
    nm_per_px = 150/(x700-x550)
    centers = color_centres(hue,chroma,legend)
    traces = {}
    for t,h in zip(TIMES,centers[3:]):
        diff = np.abs(hue[top:bottom]-h)
        selected = (np.minimum(diff,256-diff)<=hue_tolerance) & (chroma[top:bottom]>minimum_chroma)
        edges = {}
        for x in range(round(x550-48),round(x700+45)):
            ys = np.flatnonzero(selected[:,x])+top
            if len(ys) and ys[-1]-ys[0]<=4:
                edges[x] = (int(ys[0]),int(ys[-1]))
        traces[t] = edges
    groups = [TIMES,*TRIPLES]
    x660 = round(x550+110/nm_per_px)
    point = {}
    for t in (200,500,1000):
        edges = traces[t]
        window = range(x660-1,x660+2)
        upper_y = min(edges[x][0] for x in window)-1
        lower_y = max(edges[x][1] for x in window)+1
        point[t] = dict(mOD=(zero-np.mean(edges[x660]))/scale,
                        limits_mOD=[(zero-lower_y)/scale,(zero-upper_y)/scale])
    return dict(mOD_per_pixel=1/scale, legend_hues=centers,
                point660=point,
                groups={"-".join(map(str,times)):band_means(traces,times,x550,nm_per_px,zero,scale,half_band_nm)
                        for times in groups})


def band_means(traces,times,x550,nm_per_px,zero,scale,half_band_nm):
    bands = {}
    for nm in BANDS:
        xs = [x for x in range(1181) if abs(550+(x-x550)*nm_per_px-nm)<=half_band_nm]
        # Identical wavelengths for every delay; missing colors are never interpolated.
        cols = [x for x in xs if all(x+j in traces[t] for t in times for j in (-1,0,1))]
        if len(cols)<0.6*len(xs):
            bands[nm] = dict(available=False, columns=cols, requested=len(xs))
            continue
        readings = {}
        for t in times:
            edges = traces[t]
            y = np.mean([np.mean(edges[x]) for x in cols])
            # Horizontal registration ±1 px; line extent plus ±1 vertical px.
            lo = np.mean([min(edges[x+j][0] for j in (-1,0,1))-1 for x in cols])
            hi = np.mean([max(edges[x+j][1] for j in (-1,0,1))+1 for x in cols])
            readings[t] = dict(mOD=(zero-y)/scale, error_mOD=max(y-lo,hi-y)/scale)
        bands[nm] = dict(available=True,columns=cols,requested=len(xs),
                         mean_nm=550+(np.mean(cols)-x550)*nm_per_px,values=readings)
    return bands


def check_660(rgb, label, bands):
    # Independent plotting of the same wavelength in c/f (logarithmic ordinate).
    tol = label.startswith("TOL")
    top,bottom,y1,decade = (44,258,70.7,124.1) if tol else (340,553,399.7,79.3)
    per_ns = (1117.7-905.1)/3000 if tol else (1117.1-905.0)/3000
    channel = 2 if label.endswith("250") else 0
    selected = (rgb[:,:,channel]-rgb[:,:,2-channel]>100) & (rgb[:,:,1]<170)
    # Exclude the colored line samples in the legends of panels c and f.
    selected[198:229,929:965] = False
    selected[487:518,929:965] = False
    results = {}
    for t in (200,500,1000):
        x = round(905.1+per_ns*t)
        ys,_ = np.where(selected[top:bottom,x-1:x+2])
        ys = ys+top
        assert len(ys) and np.ptp(ys)<20
        value = float(10**((y1-np.median(ys))/decade))
        band = bands[660]["values"][t]["mOD"]
        results[t] = dict(panel_cf_mOD=value,panel_spectrum_mOD=band,
                          limits_cf_mOD=[10**((y1-max(ys)-1)/decade),10**((y1-min(ys)+1)/decade)],
                          relative_discrepancy=(value-band)/band)
    return results


def main():
    im = native_image()
    im.save(RUN/"fig10.png")
    rgb = np.asarray(im,dtype=int)
    hue = np.asarray(im.convert("HSV"),dtype=int)[:,:,0]
    chroma = np.ptp(rgb,axis=2)
    panels = {}
    for label,cal in PANELS.items():
        panel = digitize_panel(hue,chroma,cal)
        panel["check_660"] = check_660(rgb,label,panel["groups"]["-".join(map(str,TIMES))])
        panels[label] = panel
    print(json.dumps(panels,indent=2))


if __name__ == "__main__":
    main()
