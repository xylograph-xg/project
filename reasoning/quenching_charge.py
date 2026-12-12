"""在位移电流给出的面电荷预算下，计算任意离散猝灭剖面的光损失界。"""
import json

import numpy as np
from scipy.linalg import solve_banded
from scipy.optimize import minimize

from quenching_bounds import ETL, Film, OUT, optical_constants, pump

TEMPERATURES = [25, 47, 61, 72, 87, 107]
# Paired DCM and PL from notebook cell 38. The 74 C PL has no paired DCM here.
SHEETS = np.array([1.63801528, 1.13493431, .796914033, .658907633, .243126127, .233372157])
PL = np.array([.733, .832, .866, .885, .969, .970])
HALF_WIDTH = np.array([.011, .0125, .0385, .0103, .028, .0116])


def strongest(film, sensor, support, dose, spill=None, limit=1.):
    """Maximize loss at fixed dose (nm/us) and optional outside mass fraction."""
    w = film.w[support]
    band = np.zeros((3, len(film.x)))
    band[0, 1:] = np.diag(film.a, 1)
    band[2, :-1] = np.diag(film.a, -1)
    rhs = np.column_stack((film.c, sensor/film.w))

    def objective(fractions):
        band[1] = film.a.diagonal()
        band[1, support] += fractions*dose/w
        h, n = solve_banded((1, 1), band, rhs).T
        return sensor @ h, -dose * (h*n)[support]

    count = np.count_nonzero(support)
    initial = np.full(count, 1/count)
    constraints = [dict(type="eq", fun=lambda p: p.sum()-1, jac=lambda p: np.ones(count))]
    if spill is not None:
        outside = np.asarray(spill)[support]
        initial[:] = 0
        initial[~outside] = 1 / sum(~outside)
        constraints.append(dict(type="ineq", fun=lambda p: limit-p[outside].sum(),
                                jac=lambda p: -outside.astype(float)))
    fit = minimize(objective, initial, method="SLSQP", jac=True,
                   bounds=[(0., 1.)] * count, constraints=constraints,
                   options=dict(ftol=5e-14, maxiter=400))
    if not fit.success:
        raise RuntimeError(fit.message)
    p = np.clip(fit.x, 0, 1)
    p /= p.sum()
    if spill is not None and p[outside].sum() > limit:
        excess = p[outside].sum() - limit
        p[~outside] += excess / sum(~outside)
        p[outside] *= limit / p[outside].sum()
    value, gradient = objective(p)
    lowest = gradient.min()
    if spill is not None:
        inside_min = gradient[~outside].min()
        lowest = inside_min + limit * min(0., gradient[outside].min()-inside_min)
    gap = gradient @ p - lowest
    q = np.zeros(len(film.x))
    q[support] = dose*p/w
    np.testing.assert_allclose(film.direct(sensor[None,:], q)[0], 1-value, atol=1e-10)
    return dict(max_feasible=float(1-value), max_upper=float(1-value+gap), tangent_gap=float(gap))


def envelope(film, sensor, support, dose):
    w = film.w[support]
    response = sensor @ film.green
    diag = film.green.diagonal()[support]
    single = response[support]*film.h0[support]*dose / (w + dose*diag)
    argmin = int(np.argmin(single))
    q = np.zeros(len(film.x))
    idx = np.flatnonzero(support)[argmin]
    q[idx] = dose/film.w[idx]
    np.testing.assert_allclose(film.direct(sensor[None,:], q)[0], single[argmin], atol=1e-10)
    return dict(min_loss=float(single.min()), min_site_nm=float(film.x[idx]),
                **strongest(film, sensor, support, dose))


def run(samples=101):
    film, nk = Film(samples), optical_constants()
    results = []
    for temp, etl, sigma, pl, err in zip(TEMPERATURES, ETL, SHEETS, PL, HALF_WIDTH):
        sensor = film.sensors(pump(nk[405],405,45,etl,film.x))[0]
        # sigma in 10^12 cm^-2, kTP = 2.5e-13 cm^3/s. cm/s to nm/us = 10.
        dose = 2.5*sigma
        row = dict(C=temp, sheet_1e12_cm2=sigma, dose_nm_us=dose, measured_loss=1-pl,
                   reported_pl_half_width=err)
        for label, support in (("near",film.x<=2), ("far",film.x>=8), ("any",film.x>=0)):
            row[label] = envelope(film, sensor, support, dose)
        results.append(row)
    return results


if __name__ == "__main__":
    result = run()
    (OUT / "charge.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    for r in result:
        print(r["C"], r["measured_loss"], [[round(r[k][v],6) for v in ("min_loss","max_upper")]
                                           for k in ("near","far","any")],
              max(r[k]["tangent_gap"] for k in ("near","far","any")))
