"""Conditional occupation identity and rigorous extrema over the S2 marginal box."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


from theory_lab.cross_material_kinetics.paths import RUN
import json
import numpy as np
from theory_lab.cross_material_kinetics.oqao import rows, names
from theory_lab.cross_material_kinetics.window import first_metrics, project


def main():
    def error(u, v, l):
        return (v + l) ** 2 / ((v + l) ** 2 + u * v)


    def test(r, u, v, le, ll):
        C = v + ll
        B = r + u + le
        f = np.array([[B, -v], [-u, C]])
        p = np.array([1.0, 0])
        out = np.array([r, 0])
        full = first_metrics(f, p, out)
        reduced = first_metrics(*project(f, 0, p, out))
        expected = (C * C + u * v) / (C * (B * C - u * v))
        assert np.isclose(full["conditional_us"], expected, rtol=1e-9)
        return abs(1 - reduced["conditional_us"] / full["conditional_us"] - error(u, v, ll))


    errs = [
        [16, 3, 30, 3, 30],
        [7, 0.1, 3, 3, 5],
        [40, 0.1, 0.8, 15, 20],
        [3, 0.01, 0.8, 2, 70],
    ]
    rec = []
    rng = np.random.default_rng(20261202)
    for label, row, err in zip(names, rows, errs):
        t = np.array(row[2:])
        kmin = 1 / (t + err)
        kmax = 1 / (t - err)
        vmin, vmax = kmin[2], kmax[2]
        lmin, lmax = kmin[4], kmax[4]
        low = error(kmax[1], np.clip(lmin, vmin, vmax), lmin)
        high = max(error(kmin[1], v, lmax) for v in (vmin, vmax))
        trials = rng.uniform(kmin, kmax, size=(500, 5))
        assert all(low <= error(u, v, l) <= high for _, u, v, _, l in trials)
        diff = max(test(*ks) for ks in trials)
        rec.append(
            dict(
                sample=label,
                error_central=error(*(1 / t)[[1, 2, 4]]),
                s2_box=[low, high],
                maximum_identity_error=diff,
            )
        )
    (RUN / "missing-rates.json").write_text(json.dumps(rec, indent=2) + "\n")


if __name__ == "__main__":
    main()
