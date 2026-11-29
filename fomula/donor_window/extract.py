"""Extract the labelled left-axis data and fits from the fingerprint-bound vector PDF."""
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parents[1] / "../../process/fomula"
OUT = Path(os.environ.get("DONOR_WINDOW_OUT", BASE / "research/donor-window"))
SRC = OUT / "sources"
# Draw-order indices from page.get_drawings(). First pair is the displayed G4 control.
PANELS = {
    "R": ((227, 235, 264, 246), [(304, 304, 305, 305), (266, 268, 269, 271),
          (272, 276, 277, 280), (281, 289, 290, 292), (293, 299, 300, 303)]),
    "Y": ((107, 115, 144, 126), [(187, 187, 188, 188), (146, 148, 149, 151),
          (152, 160, 161, 164), (165, 172, 173, 175), (176, 183, 184, 186)])
}


def main():
    route = json.loads((SRC / "route.json").read_bytes())
    versions = {}
    for paper in route["papers"].values():
        pdf = BASE / paper["pdf"]
        assert hashlib.sha256(pdf.read_bytes()).hexdigest() == paper["sha"]
        if not paper["doi"]:
            doc = pymupdf.open(pdf)
    for record in route["sources"].values():
        versions[record["id"]] = hashlib.sha256((BASE / record["crop"]).read_bytes()).hexdigest()
    page = doc[67]
    shapes = page.get_drawings()
    clip = pymupdf.Rect(96, 126, 520, 295)
    scale = 3
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip)
    overlay = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    # Panel c is a derived readout. Recover marker centres, using each axis separately.
    y_rate = shapes[10]["rect"].y0
    decade = (y_rate-shapes[46]["rect"].y0)/4
    y_eff = shapes[90]["rect"].y0
    pt_percent = (y_eff-shapes[98]["rect"].y0)/20
    panel_c = {}
    for panel, rates, effs in (("R", range(58,62), (72,74,76,78)), ("Y", range(51,55), range(65,69))):
        for pct, ri, ei in zip((2,4,6,8), rates, effs):
            r,e=shapes[ri]["rect"], shapes[ei]["rect"]
            panel_c[panel+str(pct)] = dict(rate_per_us=10**((y_rate-(r.y0+r.y1)/2)/decade),
                eta_percent=80+(y_eff-(e.y0+e.y1)/2)/pt_percent,
                marker_halfheight_log10=(r.y1-r.y0)/(2*decade))
    (OUT/"panel-c.json").write_text(json.dumps(panel_c,indent=2))
    overlay.save(SRC / "original.png")
    draw = ImageDraw.Draw(overlay)
    calibrations = {}
    with (OUT / "vectors.csv").open("w") as fh:
        writer = csv.writer(fh)
        writer.writerow(["panel", "acceptor_pct", "kind", "path", "x_pt", "y_pt", "t_us", "I_over_I0"])
        for panel, (ticks, groups) in PANELS.items():
            left, right, top, bottom = [shapes[i]["rect"] for i in ticks]
            x0, y0 = left.x0, top.y0
            xs, ys = (right.x0-x0)/0.4, (bottom.y0-y0)/2
            width = shapes[groups[1][0]]["width"]
            calibrations[panel] = dict(ticks=ticks, x0=x0, y0=y0, pt_per_us=xs, pt_per_decade=ys,
                                       stroke_pt=width, paths=groups)
            for pct, (i, j, k, l) in zip((0, 2, 4, 6, 8), groups):
                for kind, start, end in (("data", i, j), ("fit", k, l)):
                    plotted = []
                    for idx in range(start, end+1):
                        lines = shapes[idx]["items"]
                        points = [lines[0][1]]+[line[2] for line in lines]
                        for x, y in points:
                            # Trim vertices hidden by the plot's clipping rectangle.
                            if x > shapes[ticks[0]+10]["rect"].x1+0.001 or y > left.y1:
                                continue
                            t, value = (x-x0)/xs, 10**((y0-y)/ys)
                            writer.writerow([panel, pct, kind, idx, x, y, t, value])
                            plotted.append((t, value))
                    if kind == "data":
                        # Reproject from calibrated units to the original rendered axes.
                        for t, value in plotted[::max(1, len(plotted)//18)]:
                            px = (x0+t*xs-clip.x0)*scale
                            py = (y0-np.log10(value)*ys-clip.y0)*scale
                            draw.ellipse((px-3, py-3, px+3, py+3), outline="#007562", width=2)
    overlay.save(SRC / "overlay.png")
    (OUT / "calibration.json").write_text(json.dumps(dict(panels=calibrations, crop_sha256=versions,
        pymupdf=pymupdf.VersionBind, numpy=np.__version__, python=sys.version.split()[0]), indent=2))


if __name__ == "__main__":
    main()
