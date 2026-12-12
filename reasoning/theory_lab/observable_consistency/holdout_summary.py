"""Summarize the frozen sample-level scoring and audit its sensitivity to the cutoff."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from statistics import mean, median

from theory_lab.observable_consistency.dorrit import RUN


def plateau(rows, cutoff, methods):
    below = [(r[m], r["number"], m) for r in rows for m in methods if r[m] <= cutoff]
    above = [(r[m], r["number"], m) for r in rows for m in methods if r[m] > cutoff]
    return {"inclusive_low": max(below), "exclusive_high": min(above)}


def main():
    pilot = json.loads((RUN / "pilot.json").read_text())
    evaluation = json.loads((RUN / "evaluation.json").read_text())
    rows = [r for r in evaluation["rows"] if r["number"] >= 20]
    control = [r for r in evaluation["rows"] if r["number"] <= 11]
    cutoff = evaluation["scale"]
    assert len(rows) == 8 and all("full" in r for r in control + rows)
    methods = ("full", "fixed", "even")
    cutoffs = sorted({0.0, cutoff, *(r[m] for r in rows for m in methods)})
    profiles = [
        {
            "cutoff": c,
            "positives": {m: [r["number"] for r in rows if r[m] > c] for m in methods},
        }
        for c in cutoffs
    ]
    kept = [r["fixed"] / r["full"] for r in rows]
    result = {
        "pilot_bands": [1 + i for i in pilot["selected"]],
        "cutoff": cutoff,
        "holdout_pure_above": sum(r["full"] > cutoff for r in control),
        "positives": next(x["positives"] for x in profiles if x["cutoff"] == cutoff),
        "retained": {"median": median(kept), "mean": mean(kept), "worst": min(kept)},
        "all_fixed_plateau": plateau(rows, cutoff, methods[:2]),
        "all_three_plateau": plateau(rows, cutoff, methods),
        "profiles": profiles,
    }
    (RUN / "summary.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print({k: v for k, v in result.items() if k != "profiles"})


if __name__ == "__main__":
    main()
