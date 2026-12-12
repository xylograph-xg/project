"""Use the untouched 300 K spectrum; retain the deposited ordinate convention."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


from theory_lab.cross_material_kinetics.paths import RUN
from io import BytesIO
from zipfile import ZipFile
import hashlib
import json
import numpy as np


def main():
    root = RUN
    file = root / "singh-Fig1.zip"
    assert hashlib.md5(file.read_bytes()).hexdigest() == "0a5bc2934a6fd6060debb14fe84e5c09"
    with ZipFile(file) as f:
        data = np.loadtxt(BytesIO(f.read("Fig1/Fig1_D/RTODMR_Fig1_D.dat")))
    out = []
    for f0 in [106.5, 1344, 1450]:
        x = data[:, 0] - f0
        y = data[:, 1]
        vals = []
        for shift in [-1, 0, 1]:
            for w in [2, 3, 4]:
                z = x - shift
                core = abs(z) <= w
                ref = (abs(z) >= 10) & (abs(z) <= 16)
                r = y - np.polyval(np.polyfit(z[ref], y[ref], 1), z)
                vals.append(r[core].mean())
                if shift == 0 and w == 3:
                    mid = r[core].mean()
                    ix = np.argmax(abs(r[core]))
                    extreme = r[core][ix]
        out.append(
            dict(
                center_MHz=f0,
                raw_band_mean=mid,
                raw_extreme=extreme,
                raw_band_span=[min(vals), max(vals)],
            )
        )
    (root / "holdout.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
