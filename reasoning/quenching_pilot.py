"""Reproduce the six-condition low-bias OLED comparison using the archived inputs."""
from research_paths import RESEARCH
import hashlib
import io

import numpy as np


INPUTS = RESEARCH / "2026-11-28/inputs"


INPUT_HASHES = {
    "optical-simulation-data.csv": "79426a75a74613d2b66daf7c89822127012b08418c599a7f5cf37c5039c0421a",
    "dETL-variation-heated-devices.csv": "ce8a8aa31cdd653a6306ca8eddcbed6b73ad91ab6a4ea68d45a1fcf89e141e08",
}


def columns(name, expected_sha=None):
    if expected_sha is None:
        expected_sha = INPUT_HASHES[name]
    raw = (INPUTS / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise ValueError(f"Input fingerprint changed: {name}")
    return np.loadtxt(io.BytesIO(raw), delimiter=",").T


def compare():
    generation = columns("dETL-variation-heated-devices.csv")
    optics = columns("optical-simulation-data.csv")
    singular = np.linalg.svd(generation / generation.sum(axis=1, keepdims=True),
                             compute_uv=False)
    print("Row-normalized generation, relative singular values:", singular / singular[0])

    # Cell 38 of the archived notebook, ordered by deposition temperature.
    sheet_density = 1e12 * np.array([1.63801528, 1.13493431, .796914033,
                                     .658907633, .243126127, .233372157])  # cm^-2
    measured = np.array([.733, .832, .866, .885, .969, .970])
    x_nm = optics[0] * 10
    radiative_rate, lifetime, escape = optics[6:9]
    n = len(x_nm)
    lap = np.diag(np.ones(n - 1), 1) + np.diag(np.ones(n - 1), -1) - 2 * np.eye(n)
    lap[0, 1] = lap[-1, -2] = 2  # Reflecting interfaces
    operator = np.diag(1 / lifetime) - 2e7 * lap / (x_nm[1] - x_nm[0]) ** 2

    def light(matrix, pump):
        density = np.linalg.solve(matrix, pump)
        return np.trapezoid(escape * radiative_rate * density, x_nm)

    baseline = [light(operator, pump) for pump in generation]
    for width in (1., 4., np.inf):
        shape = np.exp(-x_nm / width)
        profile = shape / np.trapezoid(shape, x_nm * 1e-7)  # cm^-1
        predictions = []
        for pump, sheet, reference in zip(generation, sheet_density, baseline):
            loss_rate = 2.5e-13 * sheet * profile  # s^-1
            predictions.append(light(operator + np.diag(loss_rate), pump) / reference)
        rmse = np.sqrt(np.mean((predictions - measured) ** 2))
        print(f"Width {width:g} nm, normalized PL {np.round(predictions, 5)}, RMSE {rmse:.5f}")


if __name__ == "__main__":
    compare()
