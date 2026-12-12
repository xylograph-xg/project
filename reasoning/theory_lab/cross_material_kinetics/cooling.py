"""Add a non-emitting state after every return while preserving first-RISC rates."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import numpy as np
from scipy.linalg import eig
from scipy.optimize import brentq

from theory_lab.cross_material_kinetics.oqao import bounds, centres, extract, rows
from theory_lab.cross_material_kinetics.paths import RUN


def main():
    irf, *_ = extract()
    t, counts = irf
    core = (t >= -0.3) & (t <= 2.4)
    delays = t[core] - t[counts.argmax()]
    pulse = np.maximum(0, counts[core] - counts[(t >= 10) & (t < 100)].mean())
    pulse /= pulse.sum()
    records = json.loads((RUN / "oqao.json").read_text())
    period = 1e6 / 1326
    grid = np.geomspace(1e-4, 1e3, 281)


    def optical_bins(row, cooling_us):
        isc, rad = 1000 / np.array(row[:2])
        r, u, v, le, ll = 1 / np.array(row[2:])
        c = 1 / cooling_us
        # Column generator with state order emitting S, E, L, hot S.
        K = np.array(
            [
                [isc + rad, 0, 0, -c],
                [-isc, r + u + le, -v, 0],
                [0, -u, v + ll, 0],
                [0, -r, 0, c],
            ]
        )
        poles, W = eig(K)
        weights = rad * W[0] * np.linalg.solve(W, [1, 0, 0, 0])
        assert all(poles.real > 0)
        left = bounds[:-1, None] - delays[None, :]
        exp = np.exp(-left[:, :, None] * poles)
        kernel = -np.expm1(-5 * poles) / (-np.expm1(-period * poles) * poles * 5)
        y = (exp @ (kernel * weights)) @ pulse
        assert np.max(abs(y.imag)) < 1e-12 and np.min(y.real) > 0
        return y.real


    def rate(y):
        return -np.polyfit(centres, np.log(y), 1)[0]


    out = []
    masks = []
    for row, obs in zip(rows, records):
        y = np.array([optical_bins(row, g) for g in grid])
        rates = np.array([rate(z) for z in y])
        yobs = np.array(obs["measured_bins"])
        # A free gain is allowed in every sample; retain all 18 time bins in the shape test.
        residual = np.log(y / yobs)
        shape = np.sqrt(
            np.mean((residual - residual.mean(axis=1, keepdims=True)) ** 2, axis=1)
        )
        target = 1 / obs["measured_fit_us"]
        low, high = obs["measured_fit_conditional_90_us"]
        acceptable = (rates >= 1 / high) & (rates <= 1 / low)
        masks.append(acceptable)
        roots = []
        for i in np.flatnonzero(np.diff(np.sign(rates - target))):
            g = brentq(lambda c: rate(optical_bins(row, c)) - target, grid[i], grid[i + 1])
            z = optical_bins(row, g)
            logerr = np.log(z / yobs)
            logerr -= logerr.mean()
            roots.append(dict(cooling_us=g, shape_rms_log=np.sqrt(np.mean(logerr**2))))
        fast = optical_bins(row, grid[0])
        ideal = np.array(obs["optical"]["core_full"]["bin_flux_per_us"])
        assert max(abs(fast / ideal - 1)) < 0.0003
        i = shape.argmin()
        out.append(
            dict(
                sample=obs["sample"],
                matched_lifetime_roots=roots,
                accepted_grid_points=int(acceptable.sum()),
                best_grid_shape_rms_log=shape[i],
                best_grid_shape_cooling_us=grid[i],
                minimum_fit_us=1 / rates.max(),
                grid_decay_rates_per_us=rates.tolist(),
                first_risc_mean_us=obs["first_full"]["conditional_us"],
            )
        )
    (RUN / "cooling.json").write_text(
        json.dumps(
            dict(
                grid_us=grid.tolist(),
                samples=out,
                joint_accepted_grid_points=int(np.logical_and.reduce(masks).sum()),
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
