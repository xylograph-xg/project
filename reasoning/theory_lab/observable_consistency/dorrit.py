"""Predeclared sample-level transfer check on measured Dorrit excitation/emission matrices."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import argparse
import hashlib
import io
import itertools
import json
import zipfile

import numpy as np
from theory_lab.observable_consistency.gates import OUT
from scipy.io import loadmat

from theory_lab.spectral_gate_cone import fit_middle

RUN = OUT / "dorrit"
EDGES = np.arange(310, 431, 20)
THREES = list(itertools.combinations(range(6), 3))
FULL = tuple(range(6))
ARCHIVE_SHA = "094b5a48cf9a2e4e3dbc07b0c7dbf1d57db582171e42f763196666a57b6573cd"


def inputs():
    archive = (RUN / "fluorescence.zip").read_bytes()
    assert hashlib.sha256(archive).hexdigest() == ARCHIVE_SHA
    with zipfile.ZipFile(io.BytesIO(archive)) as outer:
        payload = outer.read("dorrit.zip")
    with zipfile.ZipFile(io.BytesIO(payload)) as inner:
        d = loadmat(io.BytesIO(inner.read("dorrit.mat")), simplify_cells=True)
    eem, conc = d["EEM"], d["Y"]
    assert np.array_equal(eem["label"][0, 0], conc["label"][0, 0])
    ids, emission, excitation = eem["axisscale"][:, 0]
    assert set(ids) == set(range(1, 28))
    return eem, conc, ids, emission, excitation


def band_measurement(spectra, emission, excitation):
    rows = []
    peaks = []
    for ex in (235, 255, 275):
        col = np.flatnonzero(excitation == ex)
        if len(col) != 1 or EDGES[0] < emission[0] or EDGES[-1] > emission[-1]:
            return None
        curve = spectra[:, col[0]]
        samples = np.unique(
            np.r_[EDGES, emission[(emission > EDGES[0]) & (emission < EDGES[-1])]]
        )
        y = np.interp(samples, emission, curve)
        if not np.all(np.isfinite(y)) or max(y) <= 0:
            return None
        peaks.append(max(y))
        y /= peaks[-1]
        row = []
        for a, b in itertools.pairwise(EDGES):
            mask = (samples >= a) & (samples <= b)
            row.append(np.trapezoid(y[mask], samples[mask]) / (b - a))
        rows.append(row)
    return np.array(rows), np.array(peaks)


def threshold(y):
    # Bounds refer to per-band average intensity after scaling by the full-window peak.
    def feasible(s):
        lower, upper = np.maximum(0, y - s), y + s
        if upper.min() < 0:
            return False
        for i in range(3):
            if fit_middle(lower, upper, i) is not None:
                if np.all(lower.max(1) > 0):
                    return True
                # If some gate can be arbitrarily dim, add a tiny positive lower
                # endpoint to a channel actually inside every upper box.
                floor = np.minimum(1e-11, upper / 2)
                if fit_middle(
                    np.maximum(lower, floor), upper, i
                ) is not None and np.all(upper.max(1) > 0):
                    return True
        return False

    lo, hi = 0.0, 1.0
    if feasible(0.0):
        return 0.0
    assert feasible(hi)
    for _ in range(29):
        mid = (lo + hi) / 2
        if feasible(mid):
            hi = mid
        else:
            lo = mid
    return hi


def samples(numbers):
    eem, conc, ids, em, ex = inputs()
    rows = []
    for number in numbers:
        (index,) = np.flatnonzero(ids == number)
        measurement = band_measurement(eem["data"][index], em, ex)
        row = {
            "number": number,
            "code": str(eem["label"][0, 0][index]),
            "concentrations_uM": conc["data"][index].tolist(),
            "compounds": int(np.sum(conc["data"][index] > 0)),
        }
        if measurement is not None:
            mass, _ = measurement
            row["average"] = mass.tolist()
            row["full"] = threshold(mass)
            row["three"] = [threshold(mass[:, list(ix)]) for ix in THREES]
        rows.append(row)
    return rows


def pilot():
    rows = samples([1, 3, 5, 7, 9, 11, *range(12, 20)])
    training = [r for r in rows if r["number"] >= 12 and r.get("full", 0) > 1e-7]
    score = np.mean([np.array(r["three"]) / r["full"] for r in training], axis=0)
    best = next(i for i, v in enumerate(score) if v >= max(score) - 1e-9)
    controls = [
        r for r in rows if r["number"] <= 11 and r["compounds"] == 1 and "full" in r
    ]
    return {
        "input": ARCHIVE_SHA,
        "development": rows,
        "subsets": THREES,
        "selected": THREES[best],
        "mean_retained": score.tolist(),
        "control_scale": max(r["full"] for r in controls),
    }


def evaluate(fingerprint):
    blob = (RUN / "pilot.json").read_bytes()
    assert hashlib.sha256(blob).hexdigest() == fingerprint
    fixed = json.loads(blob)
    selected = THREES.index(tuple(fixed["selected"]))
    even = THREES.index((0, 2, 4))
    rows = samples([2, 4, 6, 8, 10, *range(20, 28)])
    for r in rows:
        if "full" not in r:
            continue
        r.update(
            fixed=r["three"][selected], even=r["three"][even], oracle=max(r["three"])
        )
    return {"pilot_sha256": fingerprint, "rows": rows, "scale": fixed["control_scale"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["pilot", "evaluate"])
    parser.add_argument("--pilot-sha")
    args = parser.parse_args()
    result = pilot() if args.stage == "pilot" else evaluate(args.pilot_sha)
    path = RUN / ("pilot.json" if args.stage == "pilot" else "evaluation.json")
    blob = (json.dumps(result, indent=2, allow_nan=False) + "\n").encode()
    if path.exists() and path.read_bytes() != blob:
        raise RuntimeError("This frozen stage already has different contents")
    path.write_bytes(blob)
    print(path.name, hashlib.sha256(blob).hexdigest())
