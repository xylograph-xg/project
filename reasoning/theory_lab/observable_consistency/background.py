"""Minimum componentwise perturbation for r fixed spectra with known background time profiles."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import itertools
import json
import zipfile

import numpy as np
from theory_lab.observable_consistency.gates import DATA, OUT
from scipy.linalg import null_space
from scipy.optimize import linprog, minimize


def dependence(x, background):
    m = x.shape[1]
    best = np.inf
    weights = None
    for tail in itertools.product([1, -1], repeat=m - 1):
        sign = np.array([1, *tail])
        signed = x * sign
        equality = np.vstack([np.ones(m), background.T * sign])
        upper = np.vstack([signed, -signed])
        fit = linprog(
            [*np.zeros(m), 1],
            A_ub=np.column_stack([upper, -np.ones(len(upper))]),
            b_ub=np.zeros(len(upper)),
            A_eq=np.column_stack([equality, np.zeros(len(equality))]),
            b_eq=np.r_[1.0, np.zeros(background.shape[1])],
            bounds=(0, None),
            method="highs",
        )
        if fit.status == 2:
            continue
        if not fit.success:
            raise RuntimeError(fit.message)
        if fit.fun < best:
            best = fit.fun
            weights = sign * fit.x[:-1]
    assert weights is not None
    assert np.allclose(background.T @ weights, 0) and abs(sum(abs(weights)) - 1) < 1e-8
    corrected = x - np.outer(x @ weights, np.sign(weights))
    assert (
        abs(np.max(abs(x - corrected)) - best) < 1e-7
        and np.linalg.norm(corrected @ weights) < 1e-7
    )
    return float(best), weights


def denoise(x, background, rank=2):
    m, n = x.shape
    basis = null_space(background.T)
    u, s, v = np.linalg.svd(x @ basis, full_matrices=False)
    base_coeff = x @ np.linalg.pinv(background.T)
    start = np.r_[
        (u[:, :rank] * np.sqrt(s[:rank])).ravel(),
        (np.sqrt(s[:rank])[:, None] * v[:rank]).ravel(),
        base_coeff.ravel(),
        0.0,
    ]
    end_a = m * rank
    end_b = end_a + rank * basis.shape[1]

    def factors(p):
        a = p[:end_a].reshape(m, rank)
        b = p[end_a:end_b].reshape(rank, -1) @ basis.T
        c = p[end_b:-1].reshape(m, background.shape[1])
        return a, b, c

    def error(p):
        a, b, c = factors(p)
        return (x - a @ b - c @ background.T).ravel()

    def jac(p):
        a, b, _ = factors(p)
        delta = np.column_stack(
            [np.kron(np.eye(m), b.T), np.kron(a, basis), np.kron(np.eye(m), background)]
        )
        return np.column_stack([np.vstack([delta, -delta]), np.ones(2 * m * n)])

    start[-1] = np.max(np.abs(error(start)))
    ans = minimize(
        lambda p: p[-1],
        start,
        jac=lambda p: np.r_[np.zeros(len(p) - 1), 1.0],
        constraints=[
            {
                "type": "ineq",
                "fun": lambda p: np.r_[p[-1] - error(p), p[-1] + error(p)],
                "jac": jac,
            }
        ],
        method="SLSQP",
        options={"ftol": 1e-10, "maxiter": 300},
    )
    fit = min([start, ans.x], key=lambda p: np.max(abs(error(p))))
    return float(np.max(abs(error(fit)))), [a.tolist() for a in factors(fit)]


def raw(sample, channels):
    with zipfile.ZipFile(DATA / "sources/cambridge.zip") as z:
        name = next(
            k
            for k in z.namelist()
            if k.startswith("TADF") and sample in k and "FigS1" in k
        )
        with z.open(name) as f:
            m = np.loadtxt(f)
    t = np.rint(m[0, 1:] * 1000).astype(int)
    field = m[1:, 0]
    masks = np.searchsorted(
        np.linspace(min(field), max(field), channels + 1)[1:-1], field, side="right"
    )
    y = np.array([m[1:, 1:][masks == i].mean(0) for i in range(channels)])
    y -= y[:, (t >= -500) & (t < -80)].mean(1)[:, None]
    windows = np.lib.stride_tricks.sliding_window_view(y, 80, axis=1).mean(-1)
    baseline = windows[:, np.arange(-500, -159) - t[0]]
    signal = windows[:, np.arange(160, 561, 100) - t[0]]
    return signal, {
        "five": np.max(abs(baseline[:, np.arange(0, 400, 80)]), axis=1),
        "rolling": np.max(abs(baseline), axis=1),
        "half_range": np.ptp(baseline, axis=1) / 2,
    }


def main():
    out = []
    for sample, channels in itertools.product(["2CzPN", "4CzIPN"], [8, 16, 32]):
        signals, errors = raw(sample, channels)
        for ruler, e in errors.items():
            x = signals / e[:, None]
            time = np.arange(x.shape[1], dtype=float)
            for count in range(3):
                if count == 0 and ruler == "half_range":
                    continue
                background = np.column_stack([np.ones_like(time), time])[:, :count]
                cells = []
                for ix in itertools.combinations(range(len(time)), 3 + count):
                    ix = list(ix)
                    r, w = dependence(x[:, ix], background[ix])
                    cells.append({"indices": ix, "error": r, "weights": w.tolist()})
                best = max(cells, key=lambda c: c["error"])
                if count == 2:
                    upper = best["error"]
                    factors = None
                else:
                    upper, factors = denoise(x, background)
                assert best["error"] < upper + 1e-6
                out.append(
                    {
                        "sample": sample,
                        "bands": channels,
                        "ruler": ruler,
                        "background_terms": count,
                        "lower": best["error"],
                        "upper": upper,
                        "short": best,
                        "channel_halfwidth": e.tolist(),
                        "fit": factors,
                    }
                )
    (OUT / "background.json").write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
