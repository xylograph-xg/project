"""Bind predictions to previously unexamined recordings and score the complete files."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


import hashlib
import json

import numpy as np

from . import OUT
from .archive_cycles import ARCHIVE, colloid, continuous_parts


def catalog():
    data = json.loads((ARCHIVE / "colloid/metadata.json").read_text())
    return {
        x["key"].split("_")[0]: x
        for x in data["files"]
        if x["key"].startswith(("469a_", "469b_"))
    }


def freeze():
    calib = json.loads((OUT / "periodic-checks.json").read_text())
    records = {}
    for tag in ("469a", "469b"):
        base = next(x for x in calib if x["tag"] == "468" + tag[-1])
        records[tag] = dict(
            calibration_file=base["tag"],
            velocity_um_s=base["velocity_um_s"],
            flat=base["flat"]["transforms"],
            landscape=base["landscape"]["transforms"],
            expected_direction="negative" if tag.endswith("a") else "positive",
        )
    payload = dict(
        source="doi:10.5281/zenodo.13908799",
        hypotheses=records,
        rule="冻结同日 467 的被动校准与 468a/b 的平均速度。469a/b 两份完整记录只作评分；主相位 0、权重 0.01/0.04；比较距含删失及单帧定位误差的带，另给粒子重抽样区间。不同文件同一制样日；检查轨迹前缀重复。",
    )
    path = OUT / "replicate-forecast.json"
    contents = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path.exists() and path.read_text() != contents:
        raise ValueError("Forecast already frozen with different input")
    if not path.exists():
        with path.open("x") as f:
            f.write(contents)
    return hashlib.sha256(contents.encode()).hexdigest()


def prefixes(path):
    fingerprint = set()
    distance = 0.0
    duration = 0.0
    with path.open() as f:
        for data in continuous_parts(f):
            fingerprint.add(
                hashlib.sha256(
                    np.ascontiguousarray(data[: min(64, len(data)), :2]).tobytes()
                ).hexdigest()
            )
            distance += (data[-1, 0] - data[0, 0]) * 0.24
            duration += (data[-1, 1] - data[0, 1]) * 0.04
    return fingerprint, distance / duration


def score():
    path = OUT / "replicate-forecast.json"
    forecast = json.loads(path.read_text())
    results = {}
    for tag, item in catalog().items():
        file = OUT / item["key"]
        if (
            hashlib.md5(file.read_bytes()).hexdigest()
            != item["checksum"].split(":")[-1]
        ):
            raise ValueError("Unexpected data version")
        obs = colloid(file)
        fp, speed = prefixes(file)
        old = forecast["hypotheses"][tag]["calibration_file"]
        development, _ = prefixes(next((ARCHIVE / "colloid").glob(old + "_*.dat")))
        h = forecast["hypotheses"][tag]
        scores = {}
        for model in ("flat", "landscape"):
            case = obs["cases"]["0.0/0.01"]
            low, high = np.array(case["transforms"]).reshape(2, 2).T
            pred = np.array(h[model]["0.0"])
            scores[model] = np.maximum(
                np.maximum(low - pred, pred - high), 0.0
            ).tolist()
        results[tag] = dict(
            measured=obs,
            speed=speed,
            matching_track_prefixes=len(fp & development),
            forecast_error=scores,
        )
    result = dict(
        forecast_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), results=results
    )
    (OUT / "replicate-checks.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print([(tag, r["speed"], r["forecast_error"]) for tag, r in results.items()])


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["freeze", "score"])
    args = parser.parse_args()
    if args.action == "freeze":
        print(freeze())
    else:
        score()
