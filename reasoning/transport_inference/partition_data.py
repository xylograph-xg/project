"""Retrospective frame-wise A/B dwell test with both edges of each clip censored."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np

from .archive_cycles import continuous_parts
from .exposure_data import EXPOSURE, catalog, digest
from .partition_clock import RUN


def transforms(count, censored, w):
    z = np.exp(-w * count)
    a = -np.expm1(-w)
    k = (1 - a * count) * z
    min_point = np.maximum(count, 1 / a + 1 / w)
    min_value = (1 - a * min_point) * np.exp(-w * min_point)
    return np.stack(
        (
            np.where(censored, 0, z),
            z,
            np.where(censored, min_value, k),
            np.where(censored, np.maximum(0, k), k),
        ),
        axis=1,
    )


def statistics(sums):
    xlo, xhi, kxlo, kxhi, ylo, yhi, kylo, kyhi, jlo, jhi = np.moveaxis(
        sums[..., 2:12] / sums[..., 0, None], -1, 0
    )
    vx = kxhi - xlo**2
    vy = kyhi - ylo**2
    cov_lo, cov_hi = jlo - xhi * yhi, jhi - xlo * ylo
    distance = np.maximum.reduce([np.zeros_like(cov_lo), cov_lo, -cov_hi])
    width = np.sqrt(np.maximum(0, vx) * np.maximum(0, vy))
    necessary_slack = np.minimum.reduce([vx, vy, width - distance])
    return np.stack(
        (
            cov_lo,
            cov_hi,
            vx,
            vy,
            width,
            necessary_slack,
            2 * jlo - kxhi - kyhi,
            2 * jhi - kxlo - kylo,
        ),
        axis=-1,
    )


def matrix_and_reversal(sums, rates):
    obs = sums[..., 2:14] / sums[..., 0, None]
    reverse = sums[..., 15:17] / sums[..., 14, None]
    reversal = np.stack(
        [obs[..., 8] - reverse[..., 1], obs[..., 9] - reverse[..., 0]], axis=-1
    )
    bounds = np.zeros((*sums.shape[:-2], 4, 4, 2))
    u, v = np.expm1(0.04 * np.array(rates))
    for block, offset in ((0, 0), (2, 4)):
        g = obs[..., offset : offset + 2]
        for i in range(2):
            bounds[..., block + i, block + i, :] = (
                obs[..., i, offset + 2 : offset + 4] - g[..., i, ::-1] ** 2
            )
        mixed = (v * g[..., 1, :] - u * g[..., 0, ::-1]) / (v - u) - g[
            ..., 0, ::-1
        ] * g[..., 1, ::-1]
        bounds[..., block, block + 1, :] = bounds[..., block + 1, block, :] = mixed
    for i in range(2):
        for j in range(2):
            start = 8 if i == j else 10
            exy = obs[..., i, start : start + 2]
            prod = obs[..., i, 1::-1] * obs[..., j, 5:3:-1]
            bounds[..., i, 2 + j, :] = bounds[..., 2 + j, i, :] = exy - prod
    mid = bounds.mean(axis=-1)
    radius = (bounds[..., 1] - bounds[..., 0]) / 2
    assert np.min(radius) > -1e-12
    center = np.linalg.eigvalsh(mid)[..., 0]
    error = np.linalg.norm(radius, ord=2, axis=(-2, -1))
    return np.stack([center - error, center + error], axis=-1), reversal


def score(path):
    rates = (0.1, 1.0)
    particles = {}
    currents = {}
    with path.open() as stream:
        for rows in continuous_parts(stream):
            if len(rows) < 401:
                continue
            bins = np.mod(rows[:, 0] * 0.24 / 4.135, 1) >= 0.5
            particle = int(rows[0, 2])
            unwrapped = np.floor(3 * rows[:, 0] * 0.24 / 4.135).astype(np.int64)
            labels = unwrapped % 3
            steps = (np.diff(labels) + 1) % 3 - 1
            true_steps = np.diff(unwrapped)
            binary_net = int(bins[-1]) - int(bins[0])
            elapsed = (len(rows) - 1) * 0.04
            currents.setdefault(particle, np.zeros(9))
            currents[particle] += [
                steps.sum(),
                elapsed,
                np.count_nonzero(true_steps != steps),
                len(steps),
                binary_net,
                1,
                (rows[-1, 0] - rows[0, 0]) * 0.24,
                np.count_nonzero(steps > 0),
                np.count_nonzero(steps < 0),
            ]
            ends = np.r_[0, 1 + np.flatnonzero(bins[1:] != bins[:-1]), len(bins)]
            counts = np.diff(ends)
            table = particles.setdefault(particle, np.zeros((len(rates), 17)))
            for reverse in (False, True):
                left = np.flatnonzero(bins[ends[:-2]] == reverse)
                right = left + 1
                clip_left, clip_right = left == 0, right == len(counts) - 1
                x = [transforms(counts[left], clip_left, rate * 0.04) for rate in rates]
                y = [
                    transforms(counts[right], clip_right, rate * 0.04) for rate in rates
                ]
                for i in range(2):
                    joint = (x[i][:, :2] * y[i][:, :2]).sum(axis=0)
                    if reverse:
                        table[i, 14:] += np.r_[len(left), joint]
                    else:
                        other = (x[i][:, :2] * y[1 - i][:, :2]).sum(axis=0)
                        table[i, :14] += np.r_[
                            len(left),
                            sum(clip_left | clip_right),
                            x[i].sum(axis=0),
                            y[i].sum(axis=0),
                            joint,
                            other,
                        ]
    arr = np.stack(list(particles.values()))
    group = arr.sum(axis=0)
    rng = np.random.default_rng(624280)
    choices = rng.integers(len(arr), size=(1600, len(arr)))
    draws = arr[choices].sum(axis=1)
    current_array = np.array([currents[particle] for particle in particles])
    total = current_array.sum(axis=0)
    current_draws = current_array[choices].sum(axis=1)

    def signed_entropy(totals):
        return (
            abs(totals[..., 0])
            * np.log(totals[..., 7] / totals[..., 8])
            / totals[..., 1]
        )

    entropy_band = np.quantile(signed_entropy(current_draws), [0.025, 0.975])
    speed_draws = 4.135 / 3 * current_draws[:, 0] / current_draws[:, 1]
    point, boot = statistics(group), statistics(draws)
    eig, reversal = matrix_and_reversal(group, rates)
    boot_eig, boot_rev = matrix_and_reversal(draws, rates)
    return {
        "particles": len(arr),
        "three_phase": {
            "signed_label_steps": int(total[0]),
            "seconds": total[1],
            "inferred_um_s": 4.135 * total[0] / (3 * total[1]),
            "cluster_interval_um_s": np.quantile(speed_draws, [0.025, 0.975]).tolist(),
            "raw_displacement_um_s": total[6] / total[1],
            "positive_negative_steps": total[7:9].astype(int).tolist(),
            "direction_entropy_rate_point_kB_s": float(abs(signed_entropy(total))),
            "direction_signed_entropy_cluster_band": entropy_band.tolist(),
            "direction_entropy_lower_edge_kB_s": max(
                0.0, entropy_band[0], -entropy_band[1]
            ),
            "aliased_steps_vs_raw_bins": int(total[2]),
            "frame_pairs": int(total[3]),
            "binary_net_edge_count": int(total[4]),
            "continuous_clips": int(total[5]),
        },
        "observed_crossings": int(group[0, 0]),
        "edge_censored_pairs": int(group[0, 1]),
        "reverse_crossings": int(group[0, 14]),
        "matrix_smallest_eigenvalue_interval": eig.tolist(),
        "matrix_cluster_interval": [
            float(np.quantile(boot_eig[:, 0], 0.025)),
            float(np.quantile(boot_eig[:, 1], 0.975)),
        ],
        "windows": [
            {
                "per_second": rate,
                "entropy_witness_interval": point[i, 6:8].tolist(),
                "entropy_witness_cluster_interval": [
                    float(np.quantile(boot[:, i, 6], 0.025)),
                    float(np.quantile(boot[:, i, 7], 0.975)),
                ],
                "entropy_per_cycle_lower_from_point": float(
                    4 * (max(0, point[i, 6]) / (1 + 2 / np.e)) ** 2
                ),
                "reversal_interval": reversal[i].tolist(),
                "reversal_cluster_interval": [
                    float(np.quantile(boot_rev[:, i, 0], 0.025)),
                    float(np.quantile(boot_rev[:, i, 1], 0.975)),
                ],
                "covariance_interval": list(point[i, :2]),
                "marginal_variance_upper": list(point[i, 2:4]),
                "absolute_covariance_bound_upper": point[i, 4],
                "conservative_slack": point[i, 5],
                "cluster_slack_percentiles": np.quantile(
                    boot[:, i, 5], [0.025, 0.975]
                ).tolist(),
            }
            for i, rate in enumerate(rates)
        ],
    }


def main():
    output = {}
    for entry in catalog():
        path = EXPOSURE / entry["key"]
        if digest(path) != entry["checksum"][4:]:
            raise ValueError(path.name)
        output[path.name] = score(path)
    (RUN / "frame-data.json").write_text(
        json.dumps(output, indent=2, allow_nan=False) + "\n"
    )
    print(output)


if __name__ == "__main__":
    main()
