"""Scan an explicit mass budget. Energy cutoffs for PTZ remain in its own receipt."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from theory_lab.cross_material_kinetics.paths import RUN
import numpy as np


def main():
    here = RUN


    def read(n):
        return json.loads((here / n).read_text())


    def window_stats(a, b, peak):
        a, b = map(np.asarray, (a, b))
        return dict(
            signal_l2=np.linalg.norm(a - b) / np.linalg.norm(a),
            peak_over_last_full=peak / a[-1],
            peak_over_largest_difference=peak / max(abs(a - b)),
            shape_distance_max=max(abs(a / a[0] - b / b[0])),
        )


    rows = []
    for v, rad_tau in zip(read("oqao.json"), [13.3, 13.8, 11.6, 12.5]):
        f, s = v["first_full"], v["first_schur"]
        a, b = [v["optical"][k] for k in ["core_full", "core_schur"]]
        rows.append(
            dict(
                material="OQAO " + v["sample"],
                removed_mass=v["exchange_mass_E"],
                first_us=[f["conditional_us"], s["conditional_us"]],
                pole_per_us=[f["pole_per_us"], s["pole_per_us"]],
                fit_us=[a["fit_us"], b["fit_us"]],
                dynamic=window_stats(
                    a["bin_flux_per_us"], b["bin_flux_per_us"], 1000 / rad_tau
                ),
            )
        )
    for v in read("kinluv.json"):
        f, s = v["full"], v["static"]
        a, b = [v["optics"][k] for k in ["full", "static"]]
        rows.append(
            dict(
                material=v["sample"],
                removed_mass=v["internal_mass"],
                first_us=[f["conditional_us"], s["conditional_us"]],
                pole_per_us=[f["pole_per_us"], s["pole_per_us"]],
                fit_us=[a["fit_us"], b["fit_us"]],
                dynamic=window_stats(
                    a["flux_bins"],
                    b["flux_bins"],
                    a["flux_bins"][-1] * a["required_peak_to_last_bin"],
                ),
            )
        )
    for row in rows:
        row["mass_budget_scan"] = []
        for q in (0.0, 0.0001, 0.0004, 0.001, 0.01, 0.05, 0.1, 0.15, 0.2, 0.4):
            removed = q >= row["removed_mass"]
            obs = {k: row[k][int(removed)] for k in ["first_us", "pole_per_us", "fit_us"]}
            row["mass_budget_scan"].append(dict(budget=q, remove=removed, **obs))
    ptz = read("ptz.json")
    out = {
        "materials": rows,
        "ptz_window": [
            window_stats(ptz["full"]["signal"], r["static"]["signal"], 1.0)
            for r in ptz["thresholds"]
        ],
    }
    (here / "thresholds.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
