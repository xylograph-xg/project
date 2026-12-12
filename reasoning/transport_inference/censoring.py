"""Selection of completed excursions in archived open-space bead trajectories."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import json
import numpy as np

from . import OUT
from .tracks import DIST, INPUTS, split_tracks, toy


def return_ticks(tracks, distance):
    x = tracks[:, :, 0]
    hit = np.maximum.accumulate(x >= distance, axis=1)
    finished = hit & (x <= 0)
    return np.where(finished.any(axis=1), finished.argmax(axis=1), np.inf)


def summarize(times):
    rows = []
    for cap in (24, 48, 95):
        valid = times[times <= cap]
        mean, cv = None, None
        if len(valid) > 1:
            mean = valid.mean()
            cv = valid.var(ddof=1) / mean**2
        rows.append(
            dict(
                cap=cap,
                total=len(times),
                completed=len(valid),
                fraction=len(valid) / len(times),
                completed_mean=mean,
                completed_cv2=cv,
                completed_poissonized=None if cv is None else cv + 1 / mean,
            )
        )
    return rows


def main():
    rng = np.random.default_rng(820314)
    rows = {}
    for name in INPUTS:
        train, test = split_tracks(name)
        scale = np.sqrt(np.mean(np.diff(train, axis=1) ** 2))
        rows[name] = {str(d): summarize(return_ticks(test, d * scale)) for d in DIST}
    iters = [toy(rng, 768, np.array([1.0])) for _ in range(24)]
    rows["sampled_brownian"] = {
        str(d): summarize(np.concatenate([return_ticks(t, d) for t in iters]))
        for d in DIST
    }
    (OUT / "censoring.json").write_text(
        json.dumps(rows, indent=2, allow_nan=False) + "\n"
    )
    for name, row in rows.items():
        print(name, [(r["completed"], r["completed_cv2"]) for r in row["3.0"]])


if __name__ == "__main__":
    main()
