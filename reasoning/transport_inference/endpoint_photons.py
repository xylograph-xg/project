"""An independent optical design with pointlike, addressable boundary ports."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np
from scipy.linalg import eigh
from scipy.stats import norm

from . import OUT
from .dose_checks import aperture
from .slabs import optical_depth


def budget(diff, prompt=0.0):
    h, m, _, _ = aperture(diff)
    vals, vec = eigh(h / np.sqrt(m[:, None] * m[None, :]) + np.eye(len(h)) * 0.15)
    vec = vec / np.sqrt(m[:, None])
    shifts = np.array([0.02, 0.18, 0.65])
    frac = (shifts[1] - shifts[0]) / (shifts[2] - shifts[0])
    funcs = []
    for i, j in ((0, 0), (-1, -1), (0, -1), (-1, 0)):
        weights = vec[i] * vec[j]
        pedestal = prompt * np.sum(weights / vals) if i == j else 0.0

        def reading(s, coef=weights, bg=pedestal):
            return np.sum(coef / (vals + np.asarray(s)[..., None]), axis=-1) + bg

        funcs.append(reading)
    y = np.array([f(shifts) for f in funcs])

    def residual(y):
        z = optical_depth(y[2] * y[3] / (y[0] * y[1]))
        return z[1] - (1 - frac) * z[0] - frac * z[2]

    grad = np.zeros_like(y)
    for i, j in np.ndindex(y.shape):
        perturb = y.astype(complex)
        perturb[i, j] += 1.0e-20j
        grad[i, j] = residual(perturb).imag / 1.0e-20
    var = np.array(
        [g @ f(shifts[:, None] + shifts[None, :]) @ g for g, f in zip(grad, funcs)]
    )
    count = np.array([f(0.0) for f in funcs])
    return dict(
        chord=residual(y),
        var_times_total_equal=var.sum() * count.sum(),
        var_times_total_optimal=(np.sqrt(var * count).sum()) ** 2,
    )


def main():
    alt = budget((9.0, 1.0))
    null = budget((9.0, 9.0))
    out = dict(homogeneous=null, layered=alt)
    for design in ("equal", "optimal"):
        key = "var_times_total_" + design
        out["local_N_" + design] = (
            (norm.ppf(0.95) * np.sqrt(null[key]) + norm.ppf(0.80) * np.sqrt(alt[key]))
            / (alt["chord"] - null["chord"])
        ) ** 2
    out["prompt"] = [
        dict(relative_normalization=p, **budget((9.0, 9.0), p))
        for p in (0.001, 0.01, 0.05, 0.15)
    ]
    (OUT / "endpoint-photons.json").write_text(json.dumps(out, indent=2) + "\n")
    print(out)


if __name__ == "__main__":
    main()
