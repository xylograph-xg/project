"""Conditional dimension test on independent BF₂ absorption spectra; signed amplitudes."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json

import numpy as np
from theory_lab.observable_consistency.background import denoise, dependence
from theory_lab.observable_consistency.gates import OUT

RUN = OUT / "bf2"


def bounds(x, background, r):
    local = []
    count = r + background.shape[1] + 1
    for gates in itertools.combinations(range(x.shape[1]), count):
        index = list(gates)
        error, w = dependence(x[:, index], background[index])
        local.append({"lower": error, "times": index, "weights": w.tolist()})
    strongest = max(local, key=lambda r: r["lower"])
    if count == x.shape[1]:
        return dict(**strongest, upper=strongest["lower"], fit=None)
    hi, fit = denoise(x, background, rank=r)
    assert strongest["lower"] <= hi + 1e-7
    return dict(**strongest, upper=hi, fit=fit)


def main():
    panels = json.loads((RUN / "bands.json").read_text())["panels"]
    result = {}
    for name, panel in panels.items():
        data = np.array(panel["mean_intensity"])
        scale = np.max(abs(data), axis=0)
        x = data / scale
        calibration = (min(scale) / scale)[:, None]
        rows = []
        for r, q in itertools.product([1, 2], [0, 1]):
            d = calibration[:, :q]
            complete = bounds(x, d, r)
            deletions = []
            for band in range(len(x)):
                remaining = np.arange(len(x)) != band
                fit = bounds(x[remaining, :], d, r)
                deletions.append(
                    {
                        "omitted_nm": panel["wavelength_windows_nm"][band],
                        "lower": fit["lower"],
                        "upper": fit["upper"],
                    }
                )
                assert fit["lower"] < complete["upper"] + 1e-7
            rows.append(
                {"r": r, "q": q, "complete": complete, "leave_one_out": deletions}
            )
            print(name, r, q, complete["lower"], complete["upper"])
        result[name] = {"peak_absolute_band_mean": scale.tolist(), "conditions": rows}
    (RUN / "results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
