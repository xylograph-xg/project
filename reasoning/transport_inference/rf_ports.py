"""Evaluate the gauge-invariant loop of the archived three-port measurements."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np

from . import OUT


def read_touchstone(path):
    with path.open() as stream:
        header = stream.readline().strip().upper().split()
        if header != ["#", "GHZ", "S", "RI", "R", "50"]:
            raise ValueError(f"Unexpected Touchstone format in {path.name}")
        matrix = np.fromstring(stream.read(), sep=" ").reshape(-1, 19)
    freq = matrix[:, 0]
    signal = (matrix[:, 1::2] + 1j * matrix[:, 2::2]).reshape(-1, 3, 3)
    db = 20 * np.log10(abs(signal))
    ij = np.arange(3)
    other = np.roll(ij, -1)
    close = (db[:, ij, other] - db[:, other, ij]).sum(axis=1)
    return freq, close


def main():
    archive = (OUT / "circulator.rar").resolve()
    data = archive.read_bytes()
    if hashlib.md5(data).hexdigest() != "431c9fd472a8745d16b0137e4d2e7b70":
        raise ValueError("Archive checksum mismatch")
    names = subprocess.check_output(["bsdtar", "-tf", archive], text=True).splitlines()
    pattern = re.compile(
        r"Meas_dup_0830_VNA/Meas_SP_3Port_0830_1p1_([A-F0-9]+)_(RAW|CAL)\.s3p"
    )
    members = {
        name: pattern.fullmatch(name).groups()
        for name in names
        if pattern.fullmatch(name)
    }
    pairs = {}
    with tempfile.TemporaryDirectory(dir=OUT) as directory:
        subprocess.run(
            ["bsdtar", "-xf", archive, "-C", directory, *members], check=True
        )
        for name, (state, kind) in sorted(members.items()):
            freq, close = read_touchstone(Path(directory) / name)
            use = (freq >= 22 - 1e-10) & (freq <= 25 + 1e-10)
            assert np.all(np.diff(freq) > 0) and use.any()
            i = np.argmin(abs(freq - 24))
            row = dict(
                frequency=freq[i],
                db24=close[i],
                band_points=int(sum(use)),
                signed_range=[close[use].min(), close[use].max()],
                abs_median=np.median(abs(close[use])),
            )
            pairs.setdefault(state, {})[kind] = row
    if not all(set(m) == {"RAW", "CAL"} for m in pairs.values()):
        raise ValueError("Missing a matched setting")
    raw = np.array([r["RAW"]["db24"] for r in pairs.values()])
    cal = np.array([r["CAL"]["db24"] for r in pairs.values()])
    summary = dict(
        states=len(cal),
        cal_db24_quantiles=np.quantile(cal, [0, 0.25, 0.5, 0.75, 1]).tolist(),
        raw_db24_quantiles=np.quantile(raw, [0, 0.25, 0.5, 0.75, 1]).tolist(),
        max_abs_shift24=np.max(abs(raw - cal)),
        median_abs_shift24=np.median(abs(raw - cal)),
        cal_bands_span_zero=sum(
            bool(r["CAL"]["signed_range"][0] <= 0 <= r["CAL"]["signed_range"][1])
            for r in pairs.values()
        ),
    )
    (OUT / "port-checks.json").write_text(
        json.dumps(
            dict(
                sha256=hashlib.sha256(data).hexdigest(), summary=summary, settings=pairs
            ),
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    print(summary)


if __name__ == "__main__":
    main()
