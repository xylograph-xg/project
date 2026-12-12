"""Retrospective two-cycle/one-cycle ratio, retaining every observed initiation."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json

import numpy as np

from .archive_cycles import add_group, continuous_parts, durations, period_crossings
from .drift_clock import universal
from .exposure_data import EXPOSURE, RUN, catalog, digest


def score(path):
    caps = {"60": 60.0, "natural": np.inf}
    groups = {key: [{}, {}] for key in caps}
    with path.open() as stream:
        for rows in continuous_parts(stream):
            if len(rows) < 401:
                continue
            x, frames, track = rows.T
            group = int(track[0])
            end = frames[-1] * 0.04
            when, which, _ = period_crossings(x, frames, 0)
            b = np.flatnonzero(which == 1)
            starts = (
                durations(when[b[0] :], which[b[0] :], end)[2]
                if len(b)
                else np.empty(0)
            )
            for key, cap in caps.items():
                for count, group_map in enumerate(groups[key], 1):
                    group_map.setdefault(group, np.zeros(8))
                    total = len(starts)
                    completed = np.arange(total) + count < total
                    stops = np.full(total, end)
                    stops[completed] = starts[count:]
                    elapsed = stops - starts
                    add_group(
                        group_map,
                        group,
                        np.minimum(elapsed, cap),
                        completed & (elapsed <= cap),
                        0.01,
                        clock_err=0.04,
                    )
    output = {}
    for key, maps in groups.items():
        array = np.stack([np.array(list(values.values())) for values in maps], axis=1)
        assert np.all(array[:, 0, 0] == array[:, 1, 0])
        rng = np.random.default_rng(20261203)
        observed = array.sum(axis=0)
        draws = array[rng.integers(len(array), size=(1600, len(array)))].sum(axis=1)

        def intervals(counts):
            one, two = counts[..., 0, 4:], counts[..., 1, 4:]
            lo = two[..., ::2] / one[..., 1::2]
            hi = np.minimum(
                1,
                np.divide(
                    two[..., 1::2],
                    one[..., ::2],
                    out=np.ones_like(lo),
                    where=one[..., ::2] > 0,
                ),
            )
            return (
                lo,
                hi,
                universal(lo[..., 0]) - hi[..., 1],
                universal(hi[..., 0]) - lo[..., 1],
            )

        lo, hi, left, right = intervals(observed)
        _, _, lo_draw, hi_draw = intervals(draws)
        output[key] = {
            "particles": len(array),
            "starts": int(observed[0, 0]),
            "completed_one_two": observed[:, 1].astype(int).tolist(),
            "ratio_intervals": np.stack([lo, hi], axis=1).tolist(),
            "gap_interval": [float(left), float(right)],
            "cluster_interval": [
                float(np.quantile(lo_draw, 0.025)),
                float(np.quantile(hi_draw, 0.975)),
            ],
        }
    return output


def main():
    results = {}
    for entry in catalog():
        path = EXPOSURE / entry["key"]
        if digest(path) != entry["checksum"][4:]:
            raise ValueError(path.name)
        results[path.name] = score(path)
    (RUN / "block-data.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n"
    )
    print([(name, values["natural"]) for name, values in results.items()])


if __name__ == "__main__":
    main()
