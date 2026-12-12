"""Compare fixed pilot bands with condition-specific bands under two observation models."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from theory_lab.observable_consistency.gates import OUT, RESEARCH

from theory_lab.gate_sensitivity.calibration import profile
from theory_lab.spectral_channel_bounds import read_traces
from theory_lab.spectral_gate_cone import directional, GATES, fit_middle

CONE = RESEARCH / "time-gate-spectral-cone"



def spectra_profile(data):
    spectra = read_traces()
    pairs = [
        ("Mes_D2", "Mes_D3", None),
        ("Mes_P", "Mes_D3", None),
        ("M_P", "M_D1", None),
        ("Mes_77", "Mes_late", 464.0),
        ("M_77", "M_late", 475.0),
    ]
    subsets = [s for n in range(2, 7) for s in itertools.combinations(range(6), n)]
    for left, right, origin in pairs:
        ab = [spectra[left], spectra[right]]
        peaks = [x[y.argmax()] if origin is None else origin for x, y in ab]
        rows = profile(ab, peaks, 128, subsets)
        fixed = next(r for r in rows if r["bands"] == [3, 4, 6])
        full = rows[-1]["bracket"]
        best = max(
            (r for r in rows if len(r["bands"]) == 3), key=lambda r: r["bracket"][0]
        )
        data[left + "/" + right] = {
            "full": full,
            "pilot": fixed["bracket"],
            "best_three": best,
            "difference_upper": full[1] - fixed["bracket"][0],
            "difference_lower": max(0.0, full[0] - fixed["bracket"][1]),
        }


def test_group(spectra):
    rows = []
    for n in range(2, spectra.shape[1] + 1):
        for indices in itertools.combinations(range(spectra.shape[1]), n):
            x = spectra[:, list(indices)]
            k = [directional(x[(i + 1) % 3], x[i], x[(i + 2) % 3])[0] for i in range(3)]
            rows.append({"bands": list(indices), "branch": k, "threshold": min(k)})
    full = rows[-1]
    optimal = [r for r in rows if r["threshold"] >= full["threshold"] - 1e-10]
    minimal_size = min(len(r["bands"]) for r in optimal)
    best_three = max(
        (r for r in rows if len(r["bands"]) == 3), key=lambda r: r["threshold"]
    )
    short = [
        [
            r["bands"]
            for r in rows
            if len(r["bands"]) <= 3 and abs(r["branch"][i] - full["branch"][i]) < 1e-9
        ]
        for i in range(3)
    ]
    assert all(short)
    return {
        "full": full,
        "smallest": [r["bands"] for r in optimal if len(r["bands"]) == minimal_size],
        "best_three": best_three,
        "per_branch_short": short,
        "rows": rows,
    }


def main():
    devices = {}
    spectra_profile(devices)
    raw = json.loads((CONE / "bands.json").read_text())
    prior = json.loads((CONE / "geometry-check.json").read_text())
    observed = {}
    for sample, levels in raw["panels"].items():
        spectra = np.array([levels["1.0"][key]["central"] for key in GATES[:3]])
        result = test_group(spectra)
        assert (
            abs(prior["experimental"][sample][0] - result["full"]["threshold"]) < 1e-9
        )
        observed[sample] = result
    rng = np.random.default_rng(20261201)
    example = None
    for draw in range(256):
        integer = rng.integers(1, 12, size=(3, 5))
        result = test_group(integer)
        if result["full"]["threshold"] > result["best_three"]["threshold"] + 0.02:
            example = dict(spectra=integer.tolist(), draw=draw + 1, **result)
            break
    assert example is not None
    k = (example["full"]["threshold"] + example["best_three"]["threshold"]) / 2
    for row in example["rows"]:
        x = integer[:, row["bands"]]
        possible = any(fit_middle(x / k, x, i) is not None for i in range(3))
        if abs(row["threshold"] - k) > 1e-7:
            assert possible == (k > row["threshold"])
    (OUT / "spectra.json").write_text(
        json.dumps(
            {"device": devices, "gated": observed, "example": example},
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
