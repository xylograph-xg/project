"""Held-out first passages along a coordinate of measured bead tracks."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import hashlib
import json
import numpy as np
from scipy.io import loadmat

from . import OUT

INPUTS = {
    "brownian_beads.mat": "1bc05922899172053126df80b28e43a645411d8b6919b1575a9a70ef4aa9d8e6",
    "750nm_mesh_size.mat": "fd11f82f60df8235f311f34940ac9fc9226348221ca17cf80a02c3436401d4cd",
}
DIST = np.array([1.5, 3.0, 5.0])
SHIFT = np.array([0.04, 0.08, 0.16])
NFRAMES = 96


def split_tracks(name):
    path = OUT / name
    if hashlib.sha256(path.read_bytes()).hexdigest() != INPUTS[name]:
        raise ValueError("Unexpected trajectory version.")
    raw = loadmat(path)["tr"]
    cuts = np.flatnonzero(np.diff(raw[:, 2]) != 0) + 1
    tracks = [a for a in np.split(raw, cuts) if len(a) >= 100]
    return [
        np.array([a[:NFRAMES, :2] - a[0, :2] for a in tracks if int(a[0, 2]) % 2 == k])
        for k in (1, 0)
    ]


def first_hits(tracks, scale):
    directions = np.concatenate((tracks, -tracks), axis=2)
    times = []
    for a in np.r_[DIST, 2 * DIST]:
        cross = directions >= a * scale
        hits = np.argmax(cross, axis=1).astype(float)
        hits[~cross.any(axis=1)] = np.inf
        times.append(hits)
    return np.stack(times, axis=1)


def readings(hits, s):
    f = np.exp(-s * hits)
    # time per trajectory/case, averaged over four correlated signed coordinates
    return f.mean(axis=-1)


def gap(means):
    half = len(DIST)
    return means[..., half:] - means[..., :half] ** 2


def toy(rng, n, amp, length=NFRAMES):
    delta = rng.normal(size=(n, length - 1, 2)) * np.asarray(amp).reshape(-1, 1, 1)
    return np.concatenate((np.zeros((n, 1, 2)), np.cumsum(delta, axis=1)), axis=1)


def study(name, rng):
    train, test = split_tracks(name)
    increments = np.diff(train, axis=1)
    scale = np.sqrt(np.mean(increments**2))
    track_sigma = np.sqrt(np.mean(increments**2, axis=(1, 2)))
    hits = first_hits(test, scale)
    # Two synthetic baselines use no holdout positions. Resample trajectories, not frames.
    sims = [[], []]
    for _ in range(80):
        for tag, amp in enumerate(
            (np.array([1.0]), rng.choice(track_sigma / scale, 512))
        ):
            times = first_hits(toy(rng, 512, amp), 1.0)
            sims[tag].append(np.array([readings(times, s).mean(axis=0) for s in SHIFT]))
    all_rows = []
    for j, s in enumerate(SHIFT):
        m = readings(hits, s)
        center = m.mean(axis=0)
        lower_gap = gap(center)
        upper_hit = center + np.isinf(hits).mean(axis=(0, 2)) * np.exp(
            -s * (NFRAMES - 1)
        )
        envelope = np.column_stack(
            (center[3:] - upper_hit[:3] ** 2, upper_hit[3:] - center[:3] ** 2)
        )
        boots = np.stack(
            [
                gap(m[rng.integers(len(m), size=len(m))].mean(axis=0))
                for k in range(1800)
            ]
        )
        baselines = []
        for sim in sims:
            vals = np.array(sim)[:, j, :]
            baselines.append(
                dict(
                    gap=gap(vals.mean(axis=0)).tolist(),
                    simulation_se=(
                        gap(vals).std(axis=0, ddof=1) / np.sqrt(len(vals))
                    ).tolist(),
                )
            )
        all_rows.append(
            dict(
                s=s,
                H=center.tolist(),
                gaps=lower_gap.tolist(),
                censor_range=envelope.tolist(),
                boot_percentiles=np.quantile(boots, [0.025, 0.975], axis=0).T.tolist(),
                models=baselines,
            )
        )
    return dict(
        name=name,
        train=len(train),
        test=len(test),
        scale_px=scale,
        adjacent_step_corr=np.mean(increments[:, 1:] * increments[:, :-1]) / scale**2,
        rows=all_rows,
    )


if __name__ == "__main__":
    rng = np.random.default_rng(60104)
    data = [study(name, rng) for name in INPUTS]
    (OUT / "trajectory-checks.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )
    for d in data:
        print(
            d["name"],
            d["train"],
            d["test"],
            d["rows"][1]["gaps"],
            d["rows"][1]["models"],
        )
