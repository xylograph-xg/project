"""Read the author-provided BF₂ data workbook and integrate the prespecified windows."""

import hashlib
import json
from research_paths import RESEARCH

import numpy as np
from openpyxl import load_workbook

RUN = RESEARCH / "observable-consistency/bf2"
WINDOWS = [(550, 580), (580, 610), (610, 640), (680, 710), (710, 740), (930, 950)]


def area(x, y, left, right):
    if left < min(x) or right > max(x):
        return None
    a = np.searchsorted(x, left, side="right") - 1
    b = np.searchsorted(x, right, side="left")
    if max(np.diff(x[a : b + 1])) > 10 or not np.isfinite(y[a : b + 1]).all():
        return None
    nodes = np.r_[left, x[(x > left) & (x < right)], right]
    values = np.interp(nodes, x, y)
    return float(
        np.sum(np.diff(nodes) * (values[:-1] + values[1:]) / 2) / (right - left)
    )


def time_traces(sheet):
    table = iter(sheet.values)
    header = next(table)
    assert header == ("Time (ps)", "570-630 nm", "700-750 nm", "930-950 nm")
    raw = np.array(list(table), dtype=float)
    times = [2, 5, 10, 20, 50, 100, 200, 500]
    result = {}
    for channel, y in zip(header[1:], raw[:, 1:].T):
        good = np.isfinite(raw[:, 0]) & np.isfinite(y)
        t, v = raw[good, 0], y[good]
        assert np.all(np.diff(t) > 0)
        rows = []
        for target in times:
            if not t[0] <= target <= t[-1]:
                rows.append(None)
                continue
            low = t[np.searchsorted(t, target, side="right") - 1]
            high = t[np.searchsorted(t, target, side="left")]
            if high - low > 0.25 * target:
                rows.append(None)
                continue
            rows.append({"neighbors_ps": [low, high], "value": np.interp(target, t, v)})
        result[channel] = rows
    return {"time_ps": times, "traces": result}


def main():
    source = RUN / "source.xlsx"
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    assert sha == "fa2fbec0a499fbd5af05ecf2347e1e7ce0c6dee673bab97c9c657539b88b97bd"
    book = load_workbook(source, read_only=True, data_only=True)
    result = {}
    for sheet in ("Figure 2a", "Figure 2c"):
        values = iter(book[sheet].values)
        header = next(values)
        assert header[0] == "Wavelength (nm)"
        rows = []
        for row in values:
            if row[0] is None:
                assert all(v is None for v in row)
                continue
            rows.append(row)
        raw = np.array(rows, dtype=float)
        assert all(np.diff(raw[:, 0]) > 0)
        kept, rejected, matrix = [], [], []
        for left, right in WINDOWS:
            series = [area(raw[:, 0], y, left, right) for y in raw[:, 1:].T]
            if None in series:
                rejected.append([left, right])
            else:
                matrix.append(series)
                kept.append([left, right])
        result[sheet] = {
            "time_windows": header[1:],
            "wavelength_windows_nm": kept,
            "missing_windows_nm": rejected,
            "mean_intensity": matrix,
        }
    kinetic = time_traces(book["Figure 2b"])
    (RUN / "time-traces.json").write_text(
        json.dumps(kinetic, indent=2, allow_nan=False) + "\n"
    )
    book.close()
    (RUN / "bands.json").write_text(
        json.dumps({"source_sha256": sha, "panels": result}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
