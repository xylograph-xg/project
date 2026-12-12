"""Resume the protocol-selected public files and score their fixed observation windows."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import argparse
import fcntl
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
from urllib.error import HTTPError

import numpy as np

from .archive_cycles import (
    ARCHIVE,
    add_group,
    analyze,
    continuous_parts,
    durations,
    period_crossings,
)
from .entrance_cycles import RUN
from .replicate_download import get
from .replicates import prefixes

EXPOSURE = RUN / "exposure"


def catalog():
    lock = json.loads((EXPOSURE / "protocol.lock.json").read_bytes())
    if (
        lock["sha256"]
        != "d826326341dc1945ba0dfeed3ebf3a1b6cbf27ea83a6dfde8e774de2ac9a3c28"
    ):
        raise ValueError("Unexpected physical scoring protocol")
    files = json.loads((ARCHIVE / "colloid/metadata.json").read_bytes())["files"]
    return [f for f in files if f["key"].startswith(("421_", "463a_"))]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "md5").hexdigest()


def download(files):
    jobs = []
    manifest = {}
    for f in files:
        dest = EXPOSURE / f["key"]
        if dest.exists():
            if digest(dest) != f["checksum"][4:]:
                raise ValueError(f"Existing {dest.name} differs from publisher copy")
            continue
        prefix = dest.with_suffix(".dat.partial")
        start = prefix.stat().st_size if prefix.exists() else 0
        parts = [prefix] if start else []
        intervals = []
        for lo in range(start, f["size"], 1024**2):
            hi = min(lo + 1024**2, f["size"])
            part = EXPOSURE / f"{dest.stem.split('_')[0]}-{lo}-{hi}.range"
            url = f"https://zenodo.org/records/13908799/files/{dest.name}?download=1"
            intervals.append((url, part, lo, hi, f["size"]))
            parts.append(part)
        jobs.append(intervals)
        manifest[dest] = f, parts
    ordered = [x for pair in zip_longest(*jobs) for x in pair if x is not None]
    pending = ordered
    for attempt in range(4):
        failed = []
        with ThreadPoolExecutor(max_workers=6) as pool:
            for job, future in [(job, pool.submit(get, job)) for job in pending]:
                try:
                    future.result()
                except HTTPError as error:
                    if error.code == 429 or error.code < 500:
                        raise
                    failed.append(job)
                except (OSError, ValueError):
                    failed.append(job)
        if not failed:
            break
        if attempt == 3:
            raise OSError(f"{len(failed)} intervals still incomplete")
        pending = failed
        time.sleep(3)
    for dest, (f, parts) in manifest.items():
        assembled = dest.with_suffix(".assembling")
        with assembled.open("wb") as stream:
            for part in parts:
                stream.write(part.read_bytes())
        if (
            assembled.stat().st_size != f["size"]
            or digest(assembled) != f["checksum"][4:]
        ):
            raise ValueError(f"Publisher verification failed for {dest.name}")
        assembled.replace(dest)
        for part in parts:
            part.unlink()
        print("verified", dest.name, flush=True)


def score(path):
    windows = {"60": 60.0, "180": 180.0, "natural": np.inf}
    groups = {k: {} for k in windows}
    velocity = {}
    with path.open() as stream:
        return score_parts(continuous_parts(stream), windows, groups, velocity)


def score_parts(parts, windows, groups, velocity):
    for rows in parts:
        if len(rows) < 401:
            continue
        x, frame, track = rows.T
        particle = int(track[0])
        disp = np.array([(x[-1] - x[0]) * 0.24, (frame[-1] - frame[0]) * 0.04])
        velocity[particle] = velocity.get(particle, 0) + disp
        for group in groups.values():
            group.setdefault(particle, np.zeros(8))
        times, which, _ = period_crossings(x, frame, 0.0)
        b = np.flatnonzero(which == 1)
        if not len(b):
            continue
        t, done, _ = durations(times[b[0] :], which[b[0] :], frame[-1] * 0.04)
        for key, cap in windows.items():
            add_group(
                groups[key],
                particle,
                np.minimum(t, cap),
                done & (t <= cap),
                0.01,
                clock_err=0.04,
            )
    v = np.array(list(velocity.values()))
    rng = np.random.default_rng(20261203)
    boot = v[rng.integers(len(v), size=(1600, len(v)))].sum(axis=1)
    result = {key: analyze(value) for key, value in groups.items()}
    return {
        "direction_groups": len(v),
        "velocity_um_s": v[:, 0].sum() / v[:, 1].sum(),
        "velocity_band": np.quantile(boot[:, 0] / boot[:, 1], [0.025, 0.975]).tolist(),
        "windows": result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["fetch", "score"])
    args = parser.parse_args()
    files = catalog()
    if args.action == "fetch":
        directory = os.open(EXPOSURE, os.O_RDONLY)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX)
            download(files)
        finally:
            os.close(directory)
        return
    results = {}
    for f in files:
        path = EXPOSURE / f["key"]
        if digest(path) != f["checksum"][4:]:
            raise ValueError(path.name)
        obs = score(path)
        if path.name.startswith("463a_"):
            probe, _ = prefixes(path)
            obs["same_day_prefix_matches"] = {}
            for old in sorted((ARCHIVE / "colloid").glob("464[ab]_*.dat")):
                reference, _ = prefixes(old)
                obs["same_day_prefix_matches"][old.name] = len(probe & reference)
        results[path.name] = {"publisher_md5": f["checksum"][4:], "observations": obs}
        print(
            path.name,
            obs["velocity_band"],
            obs["windows"]["natural"]["cluster_interval"],
        )
    (EXPOSURE / "scores.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
