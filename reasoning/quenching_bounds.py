"""同一收光条件下，从参考光损失求另一束泵浦的精确空间支持界。"""
import csv
from functools import lru_cache
import hashlib
import json

import numpy as np
from scipy.optimize import brentq, linprog

from quenching_pilot import columns
from quenching_study import RUN as OUT
from research_paths import configured

NK_SHA256 = "e30bf2e23fc2807dd4c9d90c7a7087a5f0f7bc4774bcfab436d4c27f15d33a80"
ETL = [58.7, 61.6, 60.2, 56.9, 63., 70.3]


def optical_constants():
    path = configured("QUENCHING_INPUTS", OUT) / "nk_library.csv"
    stat = path.stat()
    rows = _read_optics(path, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    return {key: row.copy() for key, row in rows.items()}


@lru_cache(maxsize=1)
def _read_optics(path, inode, size, modified, changed):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != NK_SHA256:
        raise ValueError("Optical data changed")
    reader = csv.DictReader(raw.decode("utf-8").splitlines())
    return {int(row["Wavelength (nm)"]): row for row in reader if row["Wavelength (nm)"]}


def layer_field(row, wavelength, angle, etl, active_layer=5, eml_nm=10.):
    """Layer forward/backward amplitudes, incident amplitude, wavevector and complex index."""
    def nk(name):
        return complex(float(row[name + "_n"]), float(row[name + "_k"]))

    eml = .92 * nk("TPBi") + .08 * nk("Irppy")
    indices = np.array([nk("Air"), nk("SiO2"), nk("ITO"), nk("PEDOT"), nk("TCTA"),
                        eml, nk("TPBi"), nk("Al"), nk("Air")])
    widths = np.array([0, 0, 100, 70, 20, eml_nm, etl, 100, 0])
    adm = np.sqrt(indices**2 - (indices[0] * np.sin(np.deg2rad(angle)))**2)
    kz = 2 * np.pi * adm / wavelength
    # Work backwards with a unit outgoing wave behind the cathode.
    forward, backward = 1., 0.
    for layer in reversed(range(len(indices) - 1)):
        ratio = adm[layer + 1] / adm[layer]
        mean, diff = (1 + ratio) / 2, (1 - ratio) / 2
        forward, backward = mean*forward + diff*backward, diff*forward + mean*backward
        phase = np.exp(1j * kz[layer] * widths[layer])
        forward, backward = forward/phase, backward*phase
        if layer == active_layer:
            local = forward, backward
    return local[0], local[1], forward, kz[active_layer], indices[active_layer]


def pump(row, wavelength, angle, etl, x, active_layer=5, eml_nm=10.):
    """Generation from the s-polarized internal field, incident |E| = 1."""
    fwd, back, incident, wave, medium = layer_field(row, wavelength, angle, etl, active_layer, eml_nm)
    local = fwd*np.exp(1j*wave*x) + back*np.exp(-1j*wave*x)
    # Author notebook uses equal incident irradiance. Common factors cancel.
    return np.abs(local/incident)**2 * medium.real * medium.imag


class Film:
    def __init__(self, samples=101, diffusivity=20.):
        optics = columns("optical-simulation-data.csv")
        self.x = np.linspace(0, 10, samples)
        self.w = np.full(samples, self.x[1])
        self.w[[0, -1]] *= .5
        rate, lifetime, escape = (np.interp(self.x, optics[0]*10, row) for row in optics[6:9])
        self.c = rate * escape * 1e-6
        # nm, microseconds. Finite-volume flux with reflecting walls.
        grad = np.diff(np.eye(samples), axis=0)
        stiffness = diffusivity / self.x[1] * grad.T @ grad
        self.a = stiffness / self.w[:, None] + np.diag(1e-6 / lifetime)
        self.green = np.linalg.solve(self.a, np.eye(samples))
        self.h0 = self.green @ self.c

    def sensors(self, pumps):
        rows = np.atleast_2d(pumps) * self.w
        return rows / (rows @ self.h0)[:, None]

    def direct(self, sensors, q):
        # Solve forward density for each pump independently of the adjoint LP.
        densities = np.linalg.solve(self.a + np.diag(q), (sensors / self.w).T)
        return 1 - (self.w * self.c) @ densities

    def bounds(self, sensors, support, loss):
        # z = q*h. Feasible closure: z>=0, Gz<=h0. Only free sites are kept.
        green = self.green[:, support]
        sensitivities = sensors @ green
        extrema = []
        for sign in (1, -1):
            fit = linprog(sign*sensitivities[1], A_ub=green, b_ub=self.h0,
                          A_eq=sensitivities[:1], b_eq=[loss], bounds=(0, None),
                          method="highs", options={"primal_feasibility_tolerance": 1e-9,
                                                   "dual_feasibility_tolerance": 1e-9})
            if fit.status == 2:
                return None
            if not fit.success:
                raise RuntimeError(fit.message)
            extrema.append(sign*fit.fun)
        return extrema

    def fingerprints(self, sensors):
        weights = sensors @ self.green
        capacity = weights[0] * self.h0 / self.green.diagonal()
        return weights / weights[0], capacity

    def uniform(self, sensors, loss):
        def residual(q):
            return self.direct(sensors[:1], np.full(len(self.x), q))[0] - loss
        q = brentq(residual, 0, 1e4)
        return float(self.direct(sensors[1:2], np.full(len(self.x), q))[0])


def evaluate(film, ref, test, loss, lp=True):
    sensors = film.sensors([ref, test])
    ratios, capacity = film.fingerprints(sensors)
    regions = {"near": film.x <= 2, "far": film.x >= 8, "all": film.x >= 0}
    output = {}
    for label, keep in regions.items():
        sites = np.flatnonzero(keep)
        tips = sites[[np.argmin(ratios[1, keep]), np.argmax(ratios[1, keep])]]
        assert loss < capacity[tips].min()
        limits = ratios[1, tips] * loss
        if lp:
            np.testing.assert_allclose(film.bounds(sensors, keep, loss), limits, rtol=0, atol=1e-8)
        for site, value in zip(tips, limits):
            rate = np.zeros(len(film.x))
            rate[site] = loss / (film.green[site, site] * (capacity[site] - loss))
            np.testing.assert_allclose(film.direct(sensors, rate), [loss, value], atol=1e-10)
        output[label] = limits.tolist()
    output["min_single_site_capacity"] = float(capacity.min())
    output["uniform"] = film.uniform(sensors, loss)
    return output


def design(samples=101, diffusivity=20., etl=ETL[0], loss=.267):
    film, nk = Film(samples, diffusivity), optical_constants()
    ref = pump(nk[405], 405, 45, etl, film.x)
    cases = []
    for wavelength in (365, 405, 450, 473):
        for angle in (0, 30, 45, 60):
            test = pump(nk[wavelength], wavelength, angle, etl, film.x)
            row = evaluate(film, ref, test, loss)
            row.update(nm=wavelength, degrees=angle, baseline_ratio=float(
                ((film.w*test) @ film.h0) / ((film.w*ref) @ film.h0)))
            cases.append(row)
    return cases


def checks():
    film, nk = Film(), optical_constants()
    generation = columns("dETL-variation-heated-devices.csv")
    errors, uncropped = [], []
    for etl, reference in zip(ETL, generation):
        calc = pump(nk[405], 405, 45, etl, film.x)
        uncropped.append(float(np.max(np.abs(calc/calc.max()-reference/reference.max()))))
        # Notebook cell 31 assigns fractional thicknesses into an integer array.
        replay = pump(nk[405], 405, 45, int(etl), film.x)
        errors.append(float(np.max(np.abs(replay/replay.max()-reference/reference.max()))))
    assert max(errors) < 1e-7, errors
    sensors = film.sensors(generation[[0, -1]])
    rng = np.random.default_rng(20261201)
    for _ in range(30):
        q = rng.uniform(0, 3, len(film.x))
        h = np.linalg.solve(film.a+np.diag(q), film.c)
        z = q*h
        np.testing.assert_allclose(film.direct(sensors, q), sensors @ film.green @ z, atol=2e-11)
    return dict(archived_pump_shape_errors=errors, unrounded_thickness_shape_errors=uncropped, random_forward_checks=30)


if __name__ == "__main__":
    result = dict(checks=checks(), designs=design())
    (OUT / "bounds.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    for r in result["designs"]:
        print(r["nm"], r["degrees"], *(np.round(r[k],6) for k in ("near", "far", "uniform", "baseline_ratio")))
