"""Independent forward checks on reported model witnesses and raw band normalizations."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import hashlib
import itertools
import json

import numpy as np
from theory_lab.observable_consistency.dorrit import EDGES, band_measurement, inputs
from theory_lab.observable_consistency.gap_set import solve
from theory_lab.observable_consistency.gates import OUT, RESEARCH, error_interval, read_epr


def read(name):
    return json.loads((OUT / name).read_text())


def raw_fluorescence():
    eem, _, nums, em, ex = inputs()
    covered = []
    count = 0
    edge_peaks = 0
    for index, num in enumerate(nums):
        curves = eem["data"][index]
        item = band_measurement(curves, em, ex)
        if item is None:
            continue
        normalized, peaks = item
        for j, exc in enumerate((235, 255, 275)):
            curve = curves[:, np.flatnonzero(ex == exc)[0]]
            inside = (em > EDGES[0]) & (em < EDGES[-1])
            edge_peaks += int(peaks[j] > max(curve[inside]))
            for i, (a, b) in enumerate(itertools.pairwise(EDGES)):
                nodes = np.r_[a, em[(em > a) & (em < b)], b]
                values = np.interp(nodes, em, curve)
                # Integrate the original sign-preserving piecewise linear curve.
                value = np.sum(np.diff(nodes) * (values[1:] + values[:-1]) / 2) / (
                    b - a
                )
                assert np.isclose(
                    value, normalized[j, i] * peaks[j], rtol=1e-12, atol=1e-12
                )
                count += 1
        covered.append(int(num))
    assert len(covered) == 24 and count == 432
    return {
        "raw_areas": count,
        "complete_samples": sorted(covered),
        "interpolated_boundary_peak_spectra": edge_peaks,
    }


def quartet_witnesses():
    ta = json.loads((RESEARCH / "triplet-ta-spectra/bands.json").read_text())["DCM300"]
    traces = ta["groups"]["10-20-50-100-200-500-1000"]
    times = np.array([10, 20, 50, 100, 200, 500, 1000])
    data = [
        np.array([traces[band]["values"][str(t)][key] for t in times])
        for key in ("mOD", "error_mOD")
        for band in ("730", "660")
    ]
    cases = {"4CzIPN/1": read_epr("4CzIPN", 1), "TMCz-BO/DCM300/730": (times, *data)}
    verified = {}
    for name, record in read("subsets.json").items():
        t, a, b, ea, eb = cases[name]
        lo, hi = error_interval(a, b, ea, eb, record["scale"])
        seen = set()
        for row in record["quartets"]:
            ix = row["gates"]
            curve = row["curve"]
            g = curve["scaled_gap"]
            z = np.exp(-g * (t[ix] - t[ix[0]]) / (t[ix[-1]] - t[ix[0]]))
            alpha = (1 - z) / (1 - np.exp(-g))
            n0, n1, d0, d1 = curve["endpoint_coefficients"]
            assert min(d0, d1) > 0 and g > 0
            prediction = ((1 - alpha) * n0 + alpha * n1) / (
                (1 - alpha) * d0 + alpha * d1
            )
            assert np.all(prediction >= lo[ix] - 1e-11) and np.all(
                prediction <= hi[ix] + 1e-11
            )
            seen.add(tuple(ix))
        assert seen == set(itertools.combinations(range(len(t)), 4))
        verified[name] = len(seen)
    return verified


def rate_invariance():
    # A reciprocal band ratio and time reversal are projective coordinate changes.
    rng = np.random.default_rng(2026120121)
    comparisons = 0
    for case in range(12):
        t = np.r_[0, np.cumsum(rng.integers(1, 4, size=5))]
        z = np.exp(-rng.uniform(0.12, 0.5) * t)
        y = (rng.uniform(0.3, 0.7) + z) / (1 + rng.uniform(0.1, 0.2) * z)
        e = rng.uniform(0.002, 0.012, size=len(t))
        if case % 4 == 0:
            y[3] += 0.10
        lo, hi = y - e, y + e
        original = solve(t, lo, hi, 1.0)
        reciprocal = solve(t, 1 / hi, 1 / lo, 1.0)
        reversed_t = solve(t[-1] - t[::-1], lo[::-1], hi[::-1], 1.0)
        for other in (reciprocal, reversed_t):
            assert original["near_zero_gap"] == other["near_zero_gap"]
            assert original["near_infinite_gap"] == other["near_infinite_gap"]
            assert len(original["changes"]) == len(other["changes"])
            for a, b in zip(original["changes"], other["changes"]):
                assert all(a[k] == b[k] for k in ("before", "at", "after"))
                assert np.allclose(
                    a["gap_interval"], b["gap_interval"], rtol=1e-8, atol=1e-8
                )
            comparisons += 1
    return comparisons


def bf2_witnesses():
    panels = read("bf2/bands.json")["panels"]
    n = 0
    for panel, rows in read("bf2/bias-budget.json").items():
        raw = np.array(panels[panel]["mean_intensity"])
        peaks = np.max(abs(raw), axis=0)
        for row in rows:
            spectrum, weights, baseline = map(
                np.asarray, [row["spectrum"], row["weights"], row["baseline"]]
            )
            model = (spectrum @ weights) * peaks + baseline[:, None] * max(peaks)
            error = np.max(abs(raw - model) / peaks)
            assert (
                error <= row["reading_error"]
                and abs(max(abs(baseline)) - row["upper"]) < 1e-9
            )
            n += 1
    return n


if __name__ == "__main__":
    checks = {
        "normalization": raw_fluorescence(),
        "verified_quartets": quartet_witnesses(),
        "rate_invariance_pairs": rate_invariance(),
        "original_unit_baseline_witnesses": bf2_witnesses(),
        "source_hashes": {
            key: hashlib.sha256((OUT / key).read_bytes()).hexdigest()
            for key in (
                "bf2/source.xlsx",
                "dorrit/fluorescence.zip",
                "dorrit/author-report.pdf",
                "../projective-gate-kinetics/sources/cambridge.zip",
                "../triplet-ta-spectra/bands.json",
            )
        },
    }
    (OUT / "checks.json").write_text(
        json.dumps(checks, indent=2, allow_nan=False) + "\n"
    )
    print(checks)
