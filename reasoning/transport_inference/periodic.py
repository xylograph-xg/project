"""Predict opposed-gate round trips from a passive potential and an independently fixed drift."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.linalg import solve
from scipy.optimize import brentq
from scipy.special import exprel

from . import OUT
from .archive_cycles import ARCHIVE, continuous_parts
from .commute import laplacian
from .laplace_bound import target_transform

PERIOD = 4.135
DT = 0.04
SOURCE = ARCHIVE / "colloid"


def calibrate(path):
    counts = np.zeros(64)
    lags = np.array([1, 2, 5, 8])
    sums = np.zeros(len(lags))
    denom = np.zeros(len(lags))
    with path.open() as stream:
        for rows in continuous_parts(stream):
            if len(rows) < 401:
                continue
            x = rows[:, 0] * 0.24
            # Bin centers coincide with j/64.
            bins = np.floor((x / PERIOD * 64 + 0.5) % 64).astype(int)
            counts += np.bincount(bins, minlength=64)
            for i, lag in enumerate(lags):
                delta = x[lag:] - x[:-lag]
                sums[i] += delta @ delta
                denom[i] += len(delta)
    msd = sums / denom
    diffusion = (msd[2] - msd[1]) / (2 * 3 * DT)
    pot = -np.log(counts / counts.sum())
    coeff = np.fft.rfft(pot - pot.mean()) / len(counts)
    return diffusion, coeff[1:4], msd.tolist()


def ring_generator(diff, coeff, force, n):
    theta = 2 * np.pi * np.arange(n) / n
    pot = 2 * np.real(
        np.exp(1j * theta[:, None] * np.arange(1, len(coeff) + 1)) @ coeff
    )
    dx = PERIOD / n
    edge = np.roll(pot, -1) - pot - force * dx
    forward = diff / dx**2 / exprel(edge)
    reverse = np.roll(diff / dx**2 / exprel(-edge), 1)
    w = np.zeros((n, n))
    idx = np.arange(n)
    w[idx, (idx + 1) % n] = forward
    w[idx, (idx - 1) % n] = reverse
    return laplacian(w), dx * (forward - reverse)


def steady_velocity(diff, coeff, force, n):
    backward, v = ring_generator(diff, coeff, force, n)
    eq = backward.T.copy()
    eq[-1] = 1.0
    target = np.zeros(n)
    target[-1] = 1.0
    stationary = solve(eq, target)
    return stationary @ v


def fit(diff, coeff, velocity, n):
    force = brentq(lambda f: steady_velocity(diff, coeff, f, n) - velocity, -8.0, 8.0)
    backward, _ = ring_generator(diff, coeff, force, n)
    result = {}
    for off in (0.0, 0.125):
        a = int(n * off)
        b = (a + n // 2) % n
        # archive phase definition uses a positive gate offset in physical coordinates.
        pairs = []
        for s in (0.01, 0.04):
            h = backward + s * np.eye(n)
            pairs.append(target_transform(h, a, b) * target_transform(h, b, a))
        result[str(off)] = pairs
    return dict(force=force, transforms=result)


def main():
    observation = json.loads((SOURCE / "observation.json").read_text())
    measured = json.loads((OUT / "archive-cycles.json").read_text())["colloid"]
    files = sorted(SOURCE.glob("*.dat"))
    numeric = {p.name.split("_")[0]: p for p in files}
    output = []
    for idle, drive in [("462", "464"), ("467", "468"), ("472", "473"), ("476", "478")]:
        diff, coef, msd = calibrate(numeric[idle])
        for tag in (idle, drive + "a", drive + "b"):
            speed = observation[tag]["signed_velocity_um_s"]
            record = dict(
                tag=tag,
                passive=idle,
                D_um2_s=diff,
                msd=msd,
                velocity_um_s=speed,
                potential_coefficients=[[z.real, z.imag] for z in coef],
            )
            for name, c in [("flat", np.zeros_like(coef)), ("landscape", coef)]:
                val = fit(diff, c, speed, 128)
                refined = fit(diff, c, speed, 256)
                val["mesh_shift"] = max(
                    abs(
                        np.array(refined["transforms"]["0.0"])
                        - val["transforms"]["0.0"]
                    )
                )
                val["miss"] = {}
                for off in ("0.0", "0.125"):
                    lo1, hi1, lo4, hi4 = measured[tag]["cases"][off + "/0.01"][
                        "transforms"
                    ]
                    pred = val["transforms"][off]
                    val["miss"][off] = [
                        max(low - y, y - high, 0.0)
                        for low, high, y in zip((lo1, lo4), (hi1, hi4), pred)
                    ]
                record[name] = val
            output.append(record)
            print(
                tag,
                round(diff, 5),
                record["flat"]["miss"]["0.0"],
                record["landscape"]["miss"]["0.0"],
                flush=True,
            )
    (OUT / "periodic-checks.json").write_text(
        json.dumps(output, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
