"""Replay the published OLED curve, empirical band fits, and coordinate checks."""
import hashlib
import json
import re
import zipfile
from research_paths import RESEARCH
from xml.etree import ElementTree as ET

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pymupdf
from scipy.optimize import brentq, least_squares, minimize_scalar

OUT = RESEARCH / "emission-lineshapes"
ASSET = "e6b24633a65b6ff65e170f53440d7f88f5bdf5210c480e042d5dcd915e232769"
PDF = OUT / "../../../paper/archive-volume/paper-library/assets" / ASSET / "source.pdf"
HC = 1239.841984332  # eV nm
NAMES = ("Gaussian", "Lorentzian", "Asymmetric log-normal")


def oled_curve():
    if hashlib.sha256(PDF.read_bytes()).hexdigest() != ASSET:
        raise ValueError("Fig. 6b PDF revision changed")
    with pymupdf.open(PDF) as doc:
        page = doc[6]
        panel = pymupdf.Rect(225, 40, 392, 187)
        page.get_pixmap(matrix=pymupdf.Matrix(3, 3), clip=panel).save(OUT / "fig6b.png")
        paths = page.get_drawings()
    # The path extends beyond the clipping frame. Keep only its visible knots.
    curve, = [p for p in paths if len(p["items"]) == 400 and p["color"] and p["color"][2] > .95]
    knots = [curve["items"][0][1], *(item[-1] for item in curve["items"])]
    x, y = np.array(knots).T
    left, right = paths[6]["rect"].x0, paths[1]["rect"].x0  # 400, 600 nm ticks
    zero, one = paths[23]["rect"].y0, paths[18]["rect"].y0
    w = 400 + (x - left) * 200 / (right - left)
    mask = (w >= 400) & (w <= 600)
    return w[mask], ((zero - y) / (zero - one))[mask]


def shape(name, w, center, width, height, log_rho=0):
    x = (w - center) / width
    if name == "Lorentzian":
        return height / (1 + 4*x*x)
    if name == "Gaussian" or abs(log_rho) < 1e-8:
        return height * np.exp(-4*np.log(2)*x*x)
    # Caarls et al. Eq. 1 in a chosen coordinate. Outside the support the band is zero.
    u = 2*np.sinh(log_rho)*x
    out = np.zeros_like(x)
    keep = u > -1
    out[keep] = height * np.exp(-np.log(2)*(np.log1p(u[keep])/log_rho)**2)
    return out


def fit_band(name, w, y, train):
    start = [w[train][np.argmax(y[train])], 20, 1]
    lower, upper = [435, 2, .2], [510, 100, 2]
    seeds = [start]
    if name == NAMES[2]:
        seeds = [start + [s] for s in (-1, -.1, .1, 1)]
        lower, upper = lower + [-2], upper + [2]
    fits = [least_squares(lambda p: shape(name, w[train], *p) - y[train],
                          seed, bounds=(lower, upper)) for seed in seeds]
    if not all(f.success for f in fits):
        raise RuntimeError("band optimizer failed")
    fit = min(fits, key=lambda f: f.cost)
    return fit.x, shape(name, w, *fit.x)


def local_width(w, y):
    peak = np.argmax(y)
    half = y[peak]/2
    left = np.flatnonzero(y[:peak] < half)[-1]
    right = peak + np.flatnonzero(y[peak:] < half)[0]
    def cross(i, j):
        return w[i] + (half-y[i])*(w[j]-w[i])/(y[j]-y[i])
    return cross(right-1, right) - cross(left, left+1)


def axis_check():
    center, width = 520., 80.
    sigma = width / np.sqrt(8*np.log(2))
    per_nm = lambda w: np.exp(-.5*((w-center)/sigma)**2)
    per_ev = lambda e: per_nm(HC/e)*HC/e**2
    peak = (center + np.sqrt(center**2 + 8*sigma**2))/2
    energy = HC/peak
    numerical = minimize_scalar(lambda e: -per_ev(e), bounds=(1.7,3), method="bounded")
    assert abs(numerical.x-energy) < 1e-5
    half = per_ev(energy)/2
    elo = brentq(lambda e: per_ev(e)-half, 1.6, energy)
    ehi = brentq(lambda e: per_ev(e)-half, energy, 3.4)
    w = np.linspace(320, 720, 8001)
    area_ratio = np.trapezoid(per_ev(HC/w[::-1]), HC/w[::-1]) / np.trapezoid(per_nm(w), w)
    assert abs(1-area_ratio) < 1e-7
    return dict(lambda_nm=center, fwhm_nm=width, energy_peak_ev=energy,
                naive_ev=HC/center, peak_equivalent_nm=peak, fwhm_ev=ehi-elo,
                naive_halfpoint_width_ev=HC/(center-width/2)-HC/(center+width/2),
                conserved_area_ratio=area_ratio)


def ir_inventory():
    book = OUT / "ir-spectroscopy.xlsx"
    tag = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    names, examples, full = set(), [], 0
    with zipfile.ZipFile(book) as archive, archive.open("xl/worksheets/sheet1.xml") as xml:
        for _, row in ET.iterparse(xml):
            if row.tag != tag+"row":
                continue
            number = int(row.get("r"))
            cells = {re.sub(r"[0-9]+", "", c.get("r")): c.findtext(tag+"v") for c in row}
            row.clear()
            if number == 1 or cells.get("D") is None:
                continue
            if number == 2:
                axis = np.array([float(v) for k,v in cells.items() if k != "A" and v is not None])
                assert np.array_equal(axis, np.arange(400., 800., .5))
                continue
            key = (int(cells["B"]), int(cells["C"]))
            if key in names:
                raise ValueError("duplicate ligand pair")
            names.add(key)
            values = [float(v) for k,v in cells.items() if k not in ("A","B","C") and v is not None]
            if len(values) == len(axis):
                full += 1
                if len(examples) < 3:
                    examples.append(dict(ligands=key, wavelength_at_max_nm=axis[np.argmax(values)]))
    return dict(sha256=hashlib.sha256(book.read_bytes()).hexdigest(), ligand_pairs=len(names),
                full_spectra=full, grid=[axis[0],axis[-1],len(axis)], first_rows=examples)


def main():
    w, y = oled_curve()
    assert np.all(np.diff(w) > 0)
    shoulder = (w >= 486) & (w <= 510)
    results = dict(observed_peak_nm=w[np.argmax(y)], observed_fwhm_nm=local_width(w,y),
                   wavelength_range_nm=[w.min(),w.max()], points=len(w), shoulder_points=int(sum(shoulder)))
    fig, (ax, residuals) = plt.subplots(2, 1, figsize=(7,5.7), sharex=True,
                                        gridspec_kw={"height_ratios":[2.5,1]}, layout="constrained")
    ax.plot(w, y, color="black", label="Published EL (Fig. 6b)", lw=2)
    fits = {}
    for name, color in zip(NAMES, ("#1f77b4","#c14f28","#23846a")):
        pars, prediction = fit_band(name, w, y, ~shoulder)
        all_pars, all_pred = fit_band(name, w, y, np.ones(w.size, bool))
        rmse = lambda d: float(np.sqrt(np.mean(d**2)))
        fits[name] = dict(params=pars.tolist(), train_rmse=rmse((prediction-y)[~shoulder]),
                          shoulder_rmse=rmse((prediction-y)[shoulder]),
                          full_params=all_pars.tolist(), full_rmse=rmse(all_pred-y))
        ax.plot(w,prediction,color=color,label=name,lw=1.4)
        residuals.plot(w,y-prediction,color=color,lw=1.4)
    for panel in (ax,residuals):
        panel.axvspan(486,510,color="grey",alpha=.14)
        panel.spines[["right","top"]].set_visible(False)
    residuals.axhline(0,color="#555",lw=.6)
    residuals.set(xlabel="Wavelength (nm)", ylabel="EL − fit", xlim=(400,600))
    ax.set(ylabel="Normalized EL", title="Deep-blue PSF OLED · fits exclude 486–510 nm")
    ax.legend(frameon=False)
    fig.savefig(OUT/"oled-fit.png",dpi=180)
    plt.close(fig)
    results.update(fits=fits, axis=axis_check(), ir=ir_inventory())
    (OUT/"results.json").write_text(json.dumps(results,indent=2)+"\n")
    print(json.dumps(results,indent=2))


if __name__ == "__main__":
    main()
