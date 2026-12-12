"""Audit deterministic transfer margins after unsealing the Dorrit sample-level test."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from theory_lab.observable_consistency.dorrit import RUN, THREES


def main():
    pilot = json.loads((RUN / "pilot.json").read_text())
    trial = json.loads((RUN / "evaluation.json").read_text())
    bands = pilot["selected"]
    method = THREES.index(tuple(bands))
    anchors = [r for r in pilot["development"] if r["number"] >= 12 and "average" in r]
    rows = []
    cutoff = trial["scale"]
    for r in trial["rows"]:
        if r["number"] < 20:
            continue
        bounds = []
        for a in anchors:
            difference = np.abs(np.array(r["average"]) - np.array(a["average"]))
            eps = np.max(difference)
            e_sub = np.max(difference[:, bands])
            pilot_sub = a["three"][method]
            assert abs(r["full"] - a["full"]) <= eps + 1e-7
            assert abs(r["fixed"] - pilot_sub) <= e_sub + 1e-7
            bounds.append(
                (
                    a["full"] - pilot_sub + eps + e_sub,
                    a["number"],
                    pilot_sub - e_sub,
                    a["full"] + eps,
                )
            )
        loss = r["full"] - r["fixed"]
        limit, anchor, *_ = min(bounds)
        assert -1e-7 <= loss <= limit + 1e-7
        rows.append(
            {
                "sample": r["number"],
                "anchor": anchor,
                "actual_loss": loss,
                "loss_upper": limit,
                "guaranteed_excluded": bool(max(t[2] for t in bounds) > cutoff),
                "guaranteed_compatible": bool(min(t[3] for t in bounds) <= cutoff),
            }
        )
    result = {
        "status": "post-score development; full-coordinate differences used to audit the bound",
        "rows": rows,
    }
    (RUN / "transfer-margin.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(
        "margins",
        min(r["loss_upper"] for r in rows),
        max(r["loss_upper"] for r in rows),
        "decided",
        sum(r["guaranteed_excluded"] or r["guaranteed_compatible"] for r in rows),
    )


if __name__ == "__main__":
    main()
