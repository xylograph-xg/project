"""Minimax rate error at the measured H-site symbol centres from Figure 28."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
from theory_lab.cross_material_kinetics.paths import RUN
import numpy as np
import pymupdf
from scipy.optimize import linprog, minimize_scalar


def main():
    here = RUN
    d = pymupdf.open(here.parent / "midnight-20261202/finkenzeller.pdf")[74].get_drawings()
    points = []
    for stroke in d[74:107]:
        rect = stroke["rect"]
        x = (rect.x0 + rect.x1) / 2
        y = (rect.y0 + rect.y1) / 2
        t = 1 + (x - d[3]["rect"].x0) * 9 / (d[19]["rect"].x0 - d[3]["rect"].x0)
        tau = 40 + 20 * (d[24]["rect"].y0 - y) / (d[24]["rect"].y0 - d[26]["rect"].y0)
        points.append([t, tau])


    def fit(data, gaps):
        t, tau = data.T
        w = np.exp(-np.array(gaps)[None, :] / (0.6950348 * t[:, None]))
        design = w / w.sum(axis=1)[:, None] * tau[:, None]
        # Uniform fractional rate error. Variable lifetimes are common to all temperatures.
        A = np.vstack((design, -design))
        res = linprog(
            [0] * len(gaps) + [1],
            A_ub=np.column_stack((A, -np.ones(len(A)))),
            b_ub=np.r_[np.ones(len(t)), -np.ones(len(t))],
            bounds=(0, None),
            method="highs",
        )
        assert res.success
        return dict(
            relative_rate_error=res.fun, rate_per_us=res.x[:-1].tolist(), gaps_cm=gaps
        )


    out = {"centres": points}
    for name, data in [
        ("all", np.array(points)),
        ("thermalized", np.array(points)[np.array(points)[:, 0] > 4.9]),
    ]:
        grid = np.geomspace(0.1, 100, 120)

        def score(g):
            return fit(data, [0, g])["relative_rate_error"]

        best = np.argmin([score(g) for g in grid])
        opt = minimize_scalar(
            score,
            bounds=(grid[max(0, best - 1)], grid[min(len(grid) - 1, best + 1)]),
            method="bounded",
        )
        out[name] = {
            "I_II": fit(data, [0, 2.9]),
            "I_III": fit(data, [0, 25]),
            "three": fit(data, [0, 2.9, 25]),
            "floating_gap_exploratory": fit(data, [0, opt.x]),
        }
    (here / "ir.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
