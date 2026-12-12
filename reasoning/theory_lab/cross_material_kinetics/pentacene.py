"""State number tests for fixed optical readout in pentacene:p-terphenyl."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import hashlib
import json
from theory_lab.cross_material_kinetics.paths import RUN

import numpy as np
from scipy.optimize import brentq, linprog, least_squares

here = RUN
raw = here / "figure_1_c.txt"
pairs = [(0, 1), (1, 2), (0, 2)]
edges = [np.outer(v, v) for a, b in pairs for v in [np.eye(3)[a] - np.eye(3)[b]]]
p = np.array([0.76, 0.16, 0.08])
# Unit rate 1e4/s, unit time 100 us. kISC from 62.5% and 9 ns.
kisc = 0.625 / 9e-9 / 1e4
parameters = {
    "2019": [2.8, 0.6, 0.2, 0.4, 2.2, 1.1],
    "2020": [2.2, 1.4, 0.2, 0.4, 2.8, 1.1],
}
gates = np.array([0, 0.1, 0.3, 1, 3, 10, 30.0])


def summaries():
    assert hashlib.md5(raw.read_bytes()).hexdigest() == "e2779c073be25c1d247c457ee2bd9974"
    data = np.loadtxt(raw, skiprows=1)

    rng = np.random.default_rng(20261202)
    out = []
    for i, center in enumerate([0.1065, 1.344, 1.450]):
        x = (data[:, 2 * i] - center) * 1000.0
        y = data[:, 2 * i + 1] * 1e-4
        stats = []
        for offset in [-1, 0, 1]:
            for width in [2, 3, 4]:
                z = x - offset
                ref = (abs(z) >= 10) & (abs(z) <= 16)
                mid = abs(z) <= width
                baseline = np.polyfit(z[ref], y[ref], 1)
                residual = y - np.polyval(baseline, z)
                stats.append(residual[mid].mean())
                if offset == 0 and width == 3:
                    central = residual[mid].mean()
                    arrays = [
                        residual[mid],
                        residual[ref & (z < 0)],
                        residual[ref & (z > 0)],
                    ]
                    estimates = []
                    for values in arrays:
                        # Resample contiguous blocks of up to five neighbouring frequencies per region.
                        blocks = np.array_split(values, round(len(values) / 5))
                        means = np.array([b.mean() for b in blocks])
                        estimates.append(
                            rng.choice(means, size=(10000, len(means))).mean(axis=1)
                        )
                    draw = estimates[0] - (estimates[1] + estimates[2]) / 2
                    interval = np.quantile(draw, [0.005, 0.995])
        out.append(
            dict(
                band_mean=central,
                pointwise_block_99=interval.tolist(),
                band_choice_span=[min(stats), max(stats)],
            )
        )
    return out


def contrast_model(params):
    K = np.diag(params[:3]) + sum(w * e for w, e in zip(params[3:], edges))

    def light(extra):
        t = np.linalg.solve(K + extra, p).sum()
        return 1 / (1 + kisc * t)

    ref = light(0)
    return lambda extra: light(extra) / ref - 1


def fractional_fit(g, y, delta):
    # Baseline-normalized monotone b*g/(1+c*g), c>=0, using the
    # endpoints of independent calibration intervals. Try both slope directions.
    def fit(eps):
        for orientation in (1, -1):
            z = orientation * y
            left = g * (1 - delta)
            right = g * (1 + delta)
            A = np.r_[
                np.c_[left, -(z + eps) * left],
                np.c_[-right, (z - eps) * right],
            ]
            b = np.r_[z + eps, -z + eps]
            fit = linprog(
                [0, 0],
                A_ub=A,
                b_ub=b,
                bounds=[(0, None), (0, None)],
                method="highs",
                options={"primal_feasibility_tolerance": 1e-10},
            )
            if fit.success:
                return True
        return False

    lo, hi = 0.0, max(abs(y)) + 0.0001
    for _ in range(43):
        mid = (lo + hi) / 2
        if fit(mid):
            hi = mid
        else:
            lo = mid
    return hi


def run():
    empirical = summaries()
    obs = np.array([v["band_mean"] for v in empirical])
    out = {"spectra": empirical, "control_in_1e4_s": gates.tolist(), "models": {}}
    for year, param in parameters.items():
        C = contrast_model(param)
        saturated = [C(1e6 * edge) for edge in edges]
        joint = np.array([C(g * (edges[0] + edges[1])) for g in gates])
        one = np.array([C(g * edges[0]) for g in gates])
        assert fractional_fit(gates, one, 0) < 1e-8
        matched = []
        for e, goal, sat in zip(edges, obs, saturated):
            if goal * sat > 0 and abs(goal) < abs(sat):
                scale = brentq(lambda w: C(w * e) - goal, 0, 1e5)
                assert abs(C(scale * e) - goal) < 1e-11
                matched.append(scale)
            else:
                matched.append(None)
        out["models"][year] = dict(
            saturation=saturated,
            single_line_effective_drives=matched,
            joint=joint.tolist(),
            minimum_error={
                str(d): fractional_fit(gates, joint, d) for d in [0, 0.05, 0.1, 0.2]
            },
        )
    # A calibration-box witness. Each band can have a distinct effective mixing strength.
    shifted = parameters["2019"].copy()
    shifted[0] = 2.4
    C = contrast_model(shifted)
    drives = [
        brentq(lambda g: C(g * e) - target, 0, 1e4) for e, target in zip(edges, obs)
    ]
    critical = brentq(
        lambda k: contrast_model([k, *shifted[1:]])(1e7 * edges[2]) - obs[2], 2.3, 2.5
    )
    out["within_2019_box"] = dict(
        params=shifted,
        drives=drives,
        maximum_residual=max(
            abs(C(g * e) - target) for g, e, target in zip(drives, edges, obs)
        ),
        xz_magnitude_threshold_kx=critical,
    )
    # Stronger assumption: identical effective drive for the three band averages.
    # Feasibility gives a witness; a positive local fit residual has no exclusion meaning.
    nominal = np.array(parameters["2019"])
    width = np.array([0.5, 0.2, 0.09, 0.2, 0.3, 0.2])

    def residual(x):
        C = contrast_model(x[:6])
        return (
            np.array([C(np.exp(x[-1]) * e) - target for e, target in zip(edges, obs)])
            * 1e4
        )

    lo = np.r_[nominal - width, -15.0]
    hi = np.r_[nominal + width, 15.0]
    result = least_squares(
        residual,
        np.r_[shifted, -2.0],
        bounds=(lo, hi),
        max_nfev=3000,
        ftol=1e-12,
        gtol=1e-12,
        xtol=1e-12,
    )
    out["common_effective_drive_trial"] = dict(
        params=result.x[:6].tolist(),
        drive=float(np.exp(result.x[-1])),
        max_residual=float(max(abs(result.fun)) * 1e-4),
    )
    (here / "pentacene.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    run()
