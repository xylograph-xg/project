"""Post-forecast time split: resolve drift, diffusivity and stationary density calibrations."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.special import exprel

from . import OUT
from .archive_cycles import (
    add_group,
    analyze,
    continuous_parts,
    durations,
    period_crossings,
)
from .commute import laplacian
from .laplace_bound import target_transform
from .periodic import DT, PERIOD, fit
from .replicates import catalog


def density_closure(diff, velocity, coef, n=128):
    grid = 2 * np.pi * np.arange(n) / n
    logp = 2 * np.real(np.exp(1j * grid[:, None] * np.arange(1, len(coef) + 1)) @ coef)
    pi = np.exp(logp)
    pi /= pi.sum()
    dx = PERIOD / n
    # g is the logarithmic-mean symmetric traffic of a smooth local diffusion.
    g = diff / dx**2 * pi * exprel(np.roll(logp, -1) - logp)
    current = velocity / PERIOD
    assert min(g) > abs(current) / 2
    i = np.arange(n)
    j = (i + 1) % n
    rates = np.zeros((n, n))
    rates[i, j] = (g + current / 2) / pi[i]
    rates[j, i] = (g - current / 2) / pi[j]
    h = laplacian(rates)
    np.testing.assert_allclose(pi @ h, 0.0, atol=3e-12)
    np.testing.assert_allclose(
        dx * pi @ (rates[i, j] - rates[i, (i - 1) % n]), velocity, atol=2e-12
    )
    pred = []
    for s in (0.01, 0.04):
        H = h + s * np.eye(n)
        pred.append(target_transform(H, 0, n // 2) * target_transform(H, n // 2, 0))
    return pred


def split(path):
    hist = np.zeros(64)
    parts = {}
    sums = np.zeros(2)
    den = np.zeros(2)
    distance = 0.0
    duration = 0.0
    cuts = []
    with path.open() as stream:
        for rows in continuous_parts(stream):
            if len(rows) < 401:
                continue
            mid = len(rows) // 2
            train, hold = rows[:mid], rows[mid:]
            cuts.append([train[0, 1], train[-1, 1], hold[0, 1], hold[-1, 1]])
            x = train[:, 0] * 0.24
            distance += x[-1] - x[0]
            duration += (len(x) - 1) * DT
            for j, lag in enumerate((2, 5)):
                delta = x[lag:] - x[:-lag]
                sums[j] += delta @ delta
                den[j] += len(delta)
            hist += np.bincount(
                np.floor((x / PERIOD * 64 + 0.5) % 64).astype(int), minlength=64
            )
            when, labels, big = period_crossings(hold[:, 0], hold[:, 1], 0.0)
            t, done, _ = durations(when, labels, hold[-1, 1] * DT)
            add_group(parts, int(hold[0, 2]), t, done, 0.01, clock_err=DT)
    d = np.diff(sums / den)[0] / (6 * DT)
    logp = np.log(hist / hist.sum())
    coeff = np.fft.rfft(logp) / len(logp)
    return (
        d,
        distance / duration,
        coeff[1:4],
        analyze(parts),
        np.unique(cuts, axis=0).tolist(),
    )


def main():
    data = json.loads((OUT / "periodic-checks.json").read_text())
    frozen = json.loads((OUT / "replicate-forecast.json").read_text())["hypotheses"]
    rows = {}
    for name, meta in catalog().items():
        d, speed, coeff, obs, cuts = split(OUT / meta["key"])
        source = next(r for r in data if r["tag"] == frozen[name]["calibration_file"])
        old = np.array([complex(*pair) for pair in source["potential_coefficients"]])
        models = dict(
            frozen=frozen[name]["landscape"]["0.0"],
            update_speed=fit(source["D_um2_s"], old, speed, 128)["transforms"]["0.0"],
            update_speed_D=fit(d, old, speed, 128)["transforms"]["0.0"],
            observed_stationary_density=density_closure(d, speed, coeff),
        )
        low, high = np.array(obs["transform_bands"]).T
        misses = {
            k: np.maximum(np.maximum(low - v, v - high), 0.0).tolist()
            for k, v in models.items()
        }
        rows[name] = dict(
            train_D=d,
            train_velocity=speed,
            train_log_density_coeff=[[z.real, z.imag] for z in coeff],
            split_windows=cuts,
            holdout=obs,
            models=models,
            miss_cluster=misses,
        )
    (OUT / "replicate-diagnostic.json").write_text(
        json.dumps(rows, indent=2, allow_nan=False) + "\n"
    )
    for k, x in rows.items():
        print(
            k,
            x["train_D"],
            x["train_velocity"],
            x["holdout"]["transform_bands"],
            x["models"],
        )


if __name__ == "__main__":
    main()
