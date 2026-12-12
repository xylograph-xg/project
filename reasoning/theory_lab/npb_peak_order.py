"""Read the paired marker positions from Jankus (2010), PDF page 92, Fig. 6.11."""
import hashlib
import json
from math import log10
from research_paths import PROCESS, RESEARCH
import pymupdf

SHA = "5e7847284e726c42dc71a9d206398c7d48328f981cf7d2ccbac6ccc04f2672a7"
PDF = PROCESS / "paper/archive-volume/paper-library/assets" / SHA / "source.pdf"
OUT = RESEARCH / "exciton-energy-statistics"


def extract(page):
    paths = page.get_drawings()
    ticks = [item["rect"] for item in paths if item["type"] == "s"]
    xs = sorted(rect.x0 for rect in ticks if rect.width == 0 and 3.9 < rect.height < 4.2)
    ys = sorted(rect.y0 for rect in ticks if rect.height == 0 and 3.9 < rect.width < 4.2)
    assert len(xs) == len(ys) == 3
    xdec = (xs[2] - xs[0]) / 2
    scale = .08 / (ys[2] - ys[0])
    # The three principal ticks read 1, 10, 100 ms and 2.32, 2.28, 2.24 eV.
    # Add the middle tick residual to each vertical marker envelope.
    offset = abs(2.32 - (ys[1] - ys[0])*scale - 2.28)
    readings = {}
    for name, segments in (("12K", 1), ("85K", 10)):
        markers = []
        for item in paths:
            rect = item["rect"]
            if item["fill"] != (0., 0., 0.) or len(item["items"]) != segments:
                continue
            x = (rect.x0 + rect.x1) / 2
            if abs(x - xs[2]) > .04*xdec:
                continue
            y = (rect.y0 + rect.y1) / 2
            markers.append(dict(time_s=.1*10**((x-xs[2])/xdec), peak_eV=2.32-(y-ys[0])*scale,
                                graphic_halfwidth_eV=rect.height*scale/2+offset,
                                box_pt=list(rect)))
        readings[name] = min(markers, key=lambda v: abs(log10(v["time_s"]/.1)))
    cold, hot = readings.values()
    assert abs(log10(cold["time_s"]/hot["time_s"])) < .01
    delta = cold["peak_eV"] - hot["peak_eV"]
    lower = delta - sum(v["graphic_halfwidth_eV"] for v in readings.values())
    assert lower > 0
    return dict(pdf_sha256=SHA, pdf_page=92, figure="6.11", x_ticks_pt=xs, y_ticks_pt=ys,
                readings=readings, delta_eV=delta, graphical_lower_eV=lower,
                missing_errors=["band decomposition", "spectral calibration", "sample variation"])


if __name__ == "__main__":
    assert hashlib.sha256(PDF.read_bytes()).hexdigest() == SHA
    OUT.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(PDF) as doc:
        page = doc[91]
        result = extract(page)
        page.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5),
                        clip=pymupdf.Rect(216, 138, 441, 326)).save(OUT / "fig6-11.png")
    (OUT / "npb.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
