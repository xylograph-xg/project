"""Apply the two-mode gate ratio to predefined ultrafast BF₂ kinetic readouts."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from theory_lab.observable_consistency.bf2 import RUN
from theory_lab.observable_consistency.gap_set import solve
from theory_lab.observable_consistency.gates import analyze, error_interval


def main():
    data = json.loads((RUN / "time-traces.json").read_text())
    traces = data["traces"]
    t = np.array(data["time_ps"])
    results = {}
    for name in ("700-750 nm", "930-950 nm"):
        channels = [traces[name], traces["570-630 nm"]]
        valid = np.array([(a is not None and b is not None) for a, b in zip(*channels)])
        if not np.all(valid):
            results[name] = {"not_covered_times": t[~valid].tolist()}
            continue
        a, b = [np.array([r["value"] for r in channel]) for channel in channels]
        ea, eb = max(abs(a)), max(abs(b))
        record = analyze(t, a, b, ea, eb)
        states = {}
        for label, ix in [
            ("anchors", [0, 2, 4, 6]),
            ("interleaved", [1, 3, 5, 7]),
            ("all", list(range(8))),
        ]:
            for eps in (0.01, 0.02, 0.05):
                lo, hi = error_interval(a[ix], b[ix], ea, eb, eps)
                ticks = t[ix] - t[ix[0]]
                gcd = int(np.gcd.reduce(np.diff(ticks)))
                state = solve(ticks // gcd, lo, hi, float(gcd))
                states[f"{label}/{eps}"] = state
        results[name] = {
            "full_fit": record,
            "positive_gap_sets": states,
            "trace_peak_units": [ea, eb],
        }
        print(name, record["lower"], record["upper"])
        for key, state in states.items():
            print(
                key,
                state["near_zero_gap"],
                state["near_infinite_gap"],
                [r["gap_interval"][0] for r in state["changes"]],
            )
    (RUN / "time-results.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
