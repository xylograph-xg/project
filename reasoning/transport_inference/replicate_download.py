"""Resume bounded public HTTP ranges and install only publisher-verified trajectory files."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)


from concurrent.futures import ThreadPoolExecutor
from hashlib import md5
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import time

from . import OUT
from .replicates import catalog


def get(job):
    url, target, start, end, total = job
    if target.exists() and target.stat().st_size == end - start:
        return
    req = Request(
        url,
        headers={
            "Range": f"bytes={start}-{end - 1}",
            "User-Agent": "fomula research archive verification",
        },
    )
    for attempt in range(2):
        try:
            with urlopen(req, timeout=45) as response:
                if (
                    response.status != 206
                    or response.headers["Content-Range"]
                    != f"bytes {start}-{end - 1}/{total}"
                ):
                    raise ValueError(f"Unexpected byte interval for {target.name}")
                data = response.read(end - start + 1)
                if len(data) != end - start:
                    raise ValueError("Incomplete range")
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
            return
        except HTTPError as ex:
            if ex.code == 429 or ex.code < 500 or attempt:
                raise
        except (OSError, ValueError):
            if attempt:
                raise
        time.sleep(2)


def main():
    batch = OUT / "replicate-ranges"
    batch.mkdir(exist_ok=True)
    records = catalog()
    all_jobs = []
    parts = {}
    for key, metadata in sorted(records.items()):
        dest = OUT / metadata["key"]
        if dest.exists():
            assert md5(dest.read_bytes()).hexdigest() == metadata["checksum"][4:]
            continue
        partial = dest.with_suffix(".dat.part")
        prefix = partial.stat().st_size if partial.exists() else 0
        parts[key] = [partial] if prefix else []
        jobs = []
        for start in range(prefix, metadata["size"], 1024**2):
            end = min(start + 1024**2, metadata["size"])
            piece = batch / f"{key}-{start}-{end}.range"
            parts[key].append(piece)
            url = f"https://zenodo.org/records/13908799/files/{dest.name}?download=1"
            jobs.append((url, piece, start, end, metadata["size"]))
        all_jobs.append(jobs)
    from itertools import zip_longest

    ordered = [j for row in zip_longest(*all_jobs) for j in row if j is not None]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i, _ in enumerate(pool.map(get, ordered)):
            if (i + 1) % 24 == 0:
                print(i + 1, "of", len(ordered), "verified intervals", flush=True)
    for k, files in parts.items():
        metadata = records[k]
        dest = OUT / metadata["key"]
        tmp = dest.with_suffix(".assembled")
        digest = md5()
        with tmp.open("wb") as stream:
            for part in files:
                data = part.read_bytes()
                digest.update(data)
                stream.write(data)
        if (
            digest.hexdigest() != metadata["checksum"][4:]
            or tmp.stat().st_size != metadata["size"]
        ):
            raise ValueError(f"Publisher checksum differs for {dest.name}")
        tmp.replace(dest)
        # Only this downloader's byte pieces are redundant after whole-file verification.
        for part in files:
            part.unlink()
        print(k, "verified", flush=True)
    if not any(batch.iterdir()):
        batch.rmdir()


if __name__ == "__main__":
    if not (OUT / "replicate-forecast.json").exists():
        raise ValueError("Missing frozen forecast")
    main()
