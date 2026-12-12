"""Design optical filters that separate a time gate from two other gate spectra."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.optimize import linprog
from theory_lab.spectral_gate_cone import GATES, RUN


def exposing_filters(spectra):
    """Maximise each gate's smaller transmission advantage over its two competitors."""
    n_bands = spectra.shape[1]
    weights, margins, tv_check = [], [], []
    for i, target in enumerate(spectra):
        ends = np.delete(spectra, i, axis=0)
        fit = linprog(
            np.r_[np.zeros(n_bands), -1.0],
            A_ub=np.column_stack((ends - target, np.ones(2))),
            b_ub=[0.0, 0.0],
            bounds=[(0.0, 1.0)] * n_bands + [(0.0, None)],
            method="highs",
        )
        if not fit.success:
            raise RuntimeError(fit.message)
        w = np.clip(fit.x[:-1], 0, 1)
        weights.append(w)
        margins.append(np.min((target - ends) @ w))
        # L1 distance is piecewise linear in the single mixing coefficient.
        p, s = ends
        use = p != s
        roots = np.r_[
            0.0, 1.0, np.clip((target[use] - s[use]) / (p[use] - s[use]), 0.0, 1.0)
        ]
        values = (
            np.abs(target - (roots[:, None] * p + (1 - roots[:, None]) * s)).sum(1)
            * 0.5
        )
        tv_check.append(np.min(values))
    if not np.allclose(margins, tv_check, atol=1e-9, rtol=1e-9):
        raise ArithmeticError("Filter separation and primal mixture distance disagree")
    return np.array(weights), np.array(margins)


def binary_filters(spectra):
    bands = spectra.shape[1]
    binary = np.array(
        [[(code >> k) & 1 for k in range(bands)] for code in range(2**bands)]
    )
    probs = spectra @ binary.T
    weights = []
    for i in range(3):
        gaps = probs[i] - np.max(np.delete(probs, i, axis=0), axis=0)
        weights.append(binary[np.argmax(gaps)])
    return np.array(weights)


def filter_summary(spectra, weights):
    probs = spectra @ weights.T
    margins, kthresh = [], []
    for i in range(3):
        target = probs[i, i]
        runner = np.delete(probs[:, i], i).max()
        margins.append(float(target - runner))
        if not (0 < runner < 1 and 0 < target < 1):
            kthresh.append(1.0)
        else:
            kthresh.append(
                float(np.sqrt(target / (1 - target) * (1 - runner) / runner))
            )
    return dict(
        weights=weights.tolist(),
        transmission=probs.tolist(),
        margins=margins,
        limiting_K=min(kthresh),
        K_per_gate=kthresh,
    )


def main():
    raw = json.loads((RUN / "bands.json").read_bytes())
    result = {}
    for panel, d in raw["panels"].items():
        v = np.array([d["1.0"][k]["central"] for k in GATES[:3]])
        p = v / v.sum(axis=1, keepdims=True)
        weights, margins = exposing_filters(p)
        result[panel] = {
            name: filter_summary(p, mask)
            for name, mask in [("fractional", weights), ("binary", binary_filters(p))]
        }
    # This triple has no 0/1 exposure for its middle gate.
    counter = np.array([[0.6, 0.3, 0.1], [0.4, 0.34, 0.26], [0.2, 0.4, 0.4]])
    result["binary_counterexample"] = {
        name: filter_summary(counter, mask)
        for name, mask in [
            ("fractional", exposing_filters(counter)[0]),
            ("binary", binary_filters(counter)),
        ]
    }
    rng = np.random.default_rng(280129)
    for _ in range(250):
        p = rng.dirichlet(np.ones(6), size=3)
        w, m = exposing_filters(p)
        assert min(m) >= -1e-11 and np.all((0 <= w) & (w <= 1))
    result["dual_checks"] = 250
    (RUN / "filter-results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
