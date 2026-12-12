"""Censor-aware Laplace contrasts on two previously archived physical experiments."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import warnings

import numpy as np

from . import OUT
from .frequency_ratio import lower_second

ARCHIVE = OUT.parent / "triplet-ptz-vibronics/evening-20261201"


def period_crossings(x, frame, offset):
    scaled = 2 * (x * 0.24 / 4.135 - offset)
    bins = np.floor(scaled).astype(np.int64)
    idx = np.flatnonzero(np.diff(bins))
    before, after = bins[idx], bins[idx + 1]
    steps = np.abs(after - before)
    i = np.repeat(idx, steps)
    rank = np.arange(len(i)) - np.repeat(np.cumsum(steps) - steps, steps)
    target = np.repeat(
        np.where(after > before, before + 1, before), steps
    ) + rank * np.repeat(np.sign(after - before), steps)
    when = frame[i] + (target - scaled[i]) / (scaled[i + 1] - scaled[i])
    return when * 0.04, target % 2, int(sum(steps > 1))


def durations(times, which, end):
    # Repeated visits to the current terminal keep the original start time.
    first = np.r_[True, np.diff(which) != 0] if len(which) else []
    a = times[first][which[first] == 0]
    if not len(a):
        return np.zeros(0), np.zeros(0, dtype=bool), a
    return np.diff(a, append=end), np.r_[np.ones(len(a) - 1, dtype=bool), False], a


def continuous_parts(stream):
    carry = np.empty((0, 3))
    while True:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore", message="loadtxt: input contained no data"
            )
            chunk = np.loadtxt(stream, usecols=(0, 2, 3), max_rows=160000, ndmin=2)
        rows = np.vstack([carry, chunk])
        if not len(chunk):
            if len(rows):
                yield rows
            break
        change = (np.diff(rows[:, 2]) != 0) | (np.diff(rows[:, 1]) != 1)
        parts = np.split(rows, np.flatnonzero(change) + 1)
        yield from parts[:-1]
        carry = parts[-1]


def add_group(groups, key, t, done, s, clock_err=0.0, tick=False):
    if not len(t):
        return
    # Contributions to each lower/upper transform for the whole set of starts.
    row = [len(t), int(sum(done)), t[done].sum(), (t[done] ** 2).sum()]
    for shift in (s, 4 * s):
        beta = np.log1p(shift) if tick else shift
        lower = np.where(done, np.exp(-beta * (t + clock_err)), 0.0)
        upper = np.exp(-beta * np.maximum(0.0, t - clock_err))
        row.extend((lower.sum(), upper.sum()))
    groups[key] = groups.get(key, 0) + np.array(row)


def analyze(groups, edges=None):
    group = np.array(list(groups.values()))
    if len(group) == 0:
        return {"groups": 0}
    rng = np.random.default_rng(20261203)
    data = group.sum(axis=0)

    def gap(x):
        g1lo, g1hi, g4lo, g4hi = (x[:, 4:] / x[:, 0:1]).T
        return lower_second(g1lo, 4.0, edges) - g4hi, lower_second(
            g1hi, 4.0, edges
        ) - g4lo

    low, high = gap(data[None, :])
    draws = group[rng.integers(len(group), size=(1600, len(group)))].sum(axis=1)
    blo, bhi = gap(draws)
    cv = data[3] * data[1] / data[2] ** 2 - 1
    return dict(
        groups=len(group),
        starts=int(data[0]),
        completed=int(data[1]),
        completed_cv2=cv,
        transforms=(data[4:] / data[0]).tolist(),
        transform_bands=[
            [
                np.quantile(draws[:, j] / draws[:, 0], 0.025),
                np.quantile(draws[:, j + 1] / draws[:, 0], 0.975),
            ]
            for j in (4, 6)
        ],
        gap_interval=[low[0], high[0]],
        cluster_interval=[np.quantile(blo, 0.025), np.quantile(bhi, 0.975)],
    )


def colloid(path):
    cases = {(off, s): {} for off in (0.0, 0.125) for s in (0.01, 0.02)}
    missing = 0
    count = 0
    short = 0
    multi = 0
    with path.open() as stream:
        for rows in continuous_parts(stream):
            if len(rows) < 401:
                short += len(rows)
                continue
            count += len(rows)
            f = rows[:, 1]
            for off in (0.0, 0.125):
                times, k, big = period_crossings(rows[:, 0], f, off)
                t, done, starts = durations(times, k, f[-1] * 0.04)
                if off == 0.0:
                    multi += big
                    missing += int(not len(starts))
                for s in (0.01, 0.02):
                    add_group(
                        cases[off, s], int(rows[0, 2]), t, done, s, clock_err=0.04
                    )
    return dict(
        used_rows=count,
        short_rows=short,
        multi_gate_frame_pairs=multi,
        no_start=missing,
        cases={f"{off}/{s}": analyze(g) for (off, s), g in cases.items()},
    )


def quantum(path):
    with np.load(path) as data:
        labels = data["labels"]
        time = data["t"]
    select = np.flatnonzero((labels == 0) | (labels == 1))
    tick, done, starts = durations(select, labels[select], len(labels) - 1)
    starts = starts.astype(int)
    real = np.diff(time[starts], append=time[-1])
    groups = {}
    clock = {}
    blocks = ((time[starts] - time[0]) // 60).astype(int)
    for block in np.unique(blocks):
        b = blocks == block
        add_group(groups, int(block), tick[b], done[b], 0.02, tick=True)
        add_group(clock, int(block), real[b], done[b], 0.02 / np.mean(np.diff(time)))
    return dict(
        poissonized=analyze(groups),
        four_state=analyze(groups, 3),
        timestamps=analyze(clock),
    )


def main():
    files = sorted((ARCHIVE / "colloid").glob("*.dat"))
    result = {}
    for path in files:
        res = colloid(path)
        key = path.name.split("_")[0]
        result[key] = res
        r = res["cases"]["0.0/0.01"]
        print(key, r["completed"], r["cluster_interval"], flush=True)
    dots = {
        p.name.split("-")[0]: quantum(p)
        for p in sorted((ARCHIVE / "dot").glob("*-labels.npz"))
    }
    data = dict(colloid=result, dot=dots)
    (OUT / "archive-cycles.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )
    print("dot", [(k, v["poissonized"]["starts"]) for k, v in dots.items()])


if __name__ == "__main__":
    main()
