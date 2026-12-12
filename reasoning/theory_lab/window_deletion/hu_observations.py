"""Read the publisher's unmodified Fig. 2 source workbook (OOXML with .xls suffix)."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np
from theory_lab.window_deletion.channel_audit import RUN
from theory_lab.cross_material_kinetics.window import lifetime


def read(sheet):
    with ZipFile(RUN / "hu-fig2.xls") as archive:
        root = ET.fromstring(archive.read(f"xl/worksheets/sheet{sheet}.xml"))
        shared = ["".join(e.itertext()) for e in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
    columns = {}
    for row in root.findall(".//{*}row"):
        for c in row.findall("{*}c"):
            v = c.find("{*}v")
            if v is None:
                continue
            col = c.get("r").rstrip("0123456789")
            value = shared[int(v.text)] if c.get("t") == "s" else float(v.text)
            columns.setdefault(col, {})[int(row.get("r"))] = value
    return columns


def summarize(cols, tc, yc, expected):
    assert cols[tc][1] == expected
    pairs = [(v, cols[yc].get(i)) for i, v in cols[tc].items()
             if isinstance(v, float) and isinstance(cols[yc].get(i), float)]
    t, y = np.array(pairs).T
    # Time in seconds; convert nominal 10 ns grids to integer ns before selecting bins.
    ns = np.rint(t * 1e9).astype(np.int64)
    assert np.allclose(ns, t * 1e9, rtol=0, atol=.001)
    pulse = ns[np.argmax(y)]
    rel = ns - pulse
    edges = np.arange(10000, 100001, 5000)
    samples = [y[(rel >= a) & (rel < b)] for a,b in zip(edges, edges[1:])]
    counts = [len(a) for a in samples]
    spacing = int(np.median(np.diff(ns)))
    observed = dict(time_zero_ns=int(pulse), grid_spacing_ns=spacing,
                    last_relative_us=float(rel[-1] / 1000), n=len(y), points_per_bin=counts,
                    detected_grid_gaps=int(np.sum(np.diff(ns) != spacing)))
    if min(counts) < 5000 / spacing:
        observed["status"] = "incomplete window"
        return observed
    bins = np.array([np.mean(s) for s in samples])
    centres = (edges[:-1] + edges[1:]) / 2000
    observed.update(bin_means=bins.tolist(), min_bin=float(min(bins)),
                    fit_us=float(lifetime(bins, centres)) if min(bins)>0 else None,
                    status="complete source bins; independent dark calibration unavailable")
    late = y[rel >= 150000]
    if len(late):
        observed["tail_after_150us"] = dict(n=len(late), mean=float(np.mean(late)),
                                           std=float(np.std(late)), minimum=float(np.min(late)))
    return observed


def calculate():
    p = {r["sample"]:r for r in json.loads((RUN / "hu-prediction.json").read_text())}
    film, solution = read(4), read(2)
    out = []
    for name, source, columns, t, y, label in [
        ("BNOO", "film", film, "A", "B", "2PXZBN"),
        ("BNSS", "film", film, "C", "D", "2PTZBN"),
        ("BNSeSe", "film", film, "G", "H", "BNSeSe"),
        ("BNSeSe", "solution argon", solution, "E", "F", "BNSeSe_Ar"),
    ]:
        obs = summarize(columns, t, y, label)
        rec = dict(sample=name, matrix=source, source_label=label, observation=obs)
        if obs.get("fit_us"):
            pred = p[name]["readouts"]["fluorescence"]["lifetime_us"]
            rec["signed_errors_pct_uncorrected"] = {
                key:100 * (val / obs["fit_us"] - 1) for key,val in pred.items()}
        out.append(rec)
    return out


def run():
    out = calculate()
    (RUN / "hu-observations.json").write_text(json.dumps(out, indent=2) + "\n")
    for row in out:
        o = row["observation"]
        print(row["sample"],row["matrix"],o["last_relative_us"],min(o["points_per_bin"]),
              o.get("fit_us"),o.get("tail_after_150us"),row.get("signed_errors_pct_uncorrected"))


if __name__ == "__main__":
    run()
