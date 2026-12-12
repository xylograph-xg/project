import contextlib
import fcntl
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid
import shutil
from ase.data import atomic_numbers
from .structure import load
from .report import parse

ROOT = Path(__file__).resolve().parents[1]
DATA = Path.home() / "process/QuantumLab"
METHODS = ROOT / "profiles/methods.json"
DEFAULTS = dict(threads=1, memory_mb=2048, timeout_s=600, max_atoms=100, max_ao=800)
KINDS = {"ground", "tda", "tddft", "xtb_opt", "delta_scf", "ground_opt"}


def save(path, obj):
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    temp.replace(path)


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def fields(obj, allowed):
    extra = set(obj) - set(allowed)
    if extra:
        raise ValueError(f"unknown fields: {sorted(extra)}")


def profile(step, g):
    spec = json.loads(METHODS.read_text())
    name = step["profile"]
    p = spec["defaults"] | spec["profiles"][name]
    over = step.get("override", {})
    allowed = (
        {"functional", "basis_set", "integration_grid", "number_of_roots"}
        if name == "pbe0"
        else {"basis_set", "number_of_roots"}
        if name == "hf"
        else set()
    )
    fields(over, allowed)
    p.update(over)
    if step["kind"] not in KINDS or (p["engine"] == "xTB") != (
        step["kind"] == "xtb_opt"
    ):
        raise ValueError("incompatible engine or kind")
    if p["engine"] == "PySCF":
        if importlib.metadata.version("pyscf") != p["version"]:
            raise ValueError("installed PySCF differs from method version")
        if type(p["number_of_roots"]) != int or p["number_of_roots"] < 1:
            raise ValueError("invalid number of roots")
    else:
        version = subprocess.check_output(
            ["xtb", "--version"], text=True, stderr=subprocess.STDOUT
        )
        if f"xtb version {p['version']} " not in version:
            raise ValueError("installed xTB differs from profile")
    if step["kind"] == "ground_opt":
        p["geometry_convergence"] = dict(
            optimizer="ASE BFGS", max_force_eV_A=0.02, max_steps=100
        )
    return p | dict(
        id=name,
        revision=spec["revision"],
        charge=g["charge"],
        multiplicity=g["multiplicity"],
    )


def finalize(attempt, task, receipt):
    raw = json.loads((attempt / "raw.json").read_text())
    save(attempt / "report.json", parse(raw, task, attempt))
    hashes = {
        x.name: hashlib.sha256(x.read_bytes()).hexdigest()
        for x in attempt.iterdir()
        if x.is_file()
    }
    save(receipt, dict(attempt=attempt.name, hashes=hashes))


def execute(task):
    key = digest(task)
    folder = DATA / "tasks" / key
    folder.mkdir(exist_ok=True, parents=True)
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        receipt = folder / "success.json"
        if receipt.exists():
            hit = json.loads(receipt.read_text())
            attempt = folder / hit["attempt"]
            if all(
                (attempt / k).is_file()
                and hashlib.sha256((attempt / k).read_bytes()).hexdigest() == v
                for k, v in hit["hashes"].items()
            ):
                return attempt, True
        else:
            # A worker inherits the task lock. Recover a completed atomic raw record
            # if its controller stopped before publishing the success receipt.
            for raw in folder.glob("*/raw.json"):
                old = raw.parent
                if (
                    not (old / "failure.json").exists()
                    and json.loads((old / "input.json").read_text()) == task
                ):
                    finalize(old, task, receipt)
                    return old, True
        attempt = folder / uuid.uuid4().hex
        attempt.mkdir()
        save(attempt / "input.json", task)
        env = os.environ.copy()
        scratch = attempt / "scratch"
        scratch.mkdir()
        env.update(TMPDIR=str(scratch), PYSCF_TMPDIR=str(scratch))
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        env["OMP_NUM_THREADS"] = str(task["limits"]["threads"])
        try:
            with (attempt / "stdout.log").open("w") as log:
                proc = subprocess.Popen(
                    [sys.executable, "-m", "quantumlab.worker"],
                    cwd=attempt,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                    pass_fds=(lock.fileno(),),
                )
                try:
                    import psutil

                    process = psutil.Process(proc.pid)
                    start = time.monotonic()
                    while proc.poll() is None:
                        children = process.children(recursive=True)
                        rss = 0
                        for child in [process, *children]:
                            with contextlib.suppress(psutil.NoSuchProcess):
                                rss += child.memory_info().rss
                        if (
                            rss > task["limits"]["memory_mb"] * 1048576
                            or time.monotonic() - start > task["limits"]["timeout_s"]
                        ):
                            for child in children:
                                with contextlib.suppress(psutil.NoSuchProcess):
                                    child.kill()
                            raise RuntimeError("wall time or RSS budget exceeded")
                        time.sleep(0.15)
                    if proc.returncode:
                        raise RuntimeError(f"worker failed, see {attempt}/stdout.log")
                except BaseException:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                    raise
            finalize(attempt, task, receipt)
        except BaseException as exc:
            save(
                attempt / "failure.json", dict(error=str(exc), type=type(exc).__name__)
            )
            raise
    return attempt, False


def run(config):
    config = Path(config).resolve()
    batch = DATA / "runs" / uuid.uuid4().hex
    batch.mkdir(parents=True)
    shutil.copyfile(config, batch / "config.json")
    cfg = json.loads((batch / "config.json").read_text())
    fields(cfg, ["inputs", "steps", "limits", "reason"])
    limits = DEFAULTS | cfg.get("limits", {})
    fields(limits, DEFAULTS)
    for k, cap in dict(
        threads=16, memory_mb=49152, timeout_s=86400, max_atoms=10000, max_ao=10000
    ).items():
        if type(limits[k]) != int or not 1 <= limits[k] <= cap:
            raise ValueError("invalid limit " + k)
    if not cfg["inputs"] or not cfg["steps"]:
        raise ValueError("empty workflow")
    steps = {}
    for s in cfg["steps"]:
        fields(
            s,
            [
                "id",
                "kind",
                "profile",
                "geometry_from",
                "override",
                "ion_multiplicities",
            ],
        )
        dep = s.get("geometry_from")
        if dep and (
            dep not in steps or steps[dep]["kind"] not in ("xtb_opt", "ground_opt")
        ):
            raise ValueError("geometry_from must reference a preceding optimization")
        if s["id"] in steps:
            raise ValueError("duplicate step id")
        steps[s["id"]] = s
    code = digest(
        {f.name: f.read_text() for f in sorted((ROOT / "quantumlab").glob("*.py"))}
    )
    builds = sorted(f.name for f in (Path(sys.prefix) / "conda-meta").glob("*.json"))
    runtime_src = ROOT.parent / "ChemRuntime/chemruntime"
    environment = digest(
        [builds, sys.version, {f.name: f.read_text() for f in runtime_src.glob("*.py")}]
    )
    save(
        batch / "environment.json",
        dict(
            python=sys.version,
            conda_builds=builds,
            environment_hash=environment,
            code_hash=code,
        ),
    )
    rows = []
    print(batch, flush=True)
    for j, item in enumerate(cfg["inputs"]):
        try:
            fields(
                item,
                [
                    "file",
                    "charge",
                    "multiplicity",
                    "risk_tags",
                    "ensemble",
                    "dihedral",
                    "geometry_label",
                    "registry_conformer",
                    "registry_root",
                ],
            )
            label = item.get(
                "geometry_label", "input geometry; stationary point unconfirmed"
            )
            if "registry_conformer" in item:
                from .registry import export

                if "file" in item:
                    raise ValueError("choose exactly one geometry source")
                copy = batch / f"{j}.xyz"
                label = export(item, config.parent, copy)
            else:
                source = (config.parent / item["file"]).resolve()
                copy = batch / (str(j) + source.suffix)
                shutil.copyfile(source, copy)
            count = 0
            for count, g in enumerate(
                load(copy, item["charge"], item["multiplicity"]), 1
            ):
                if len(g["symbols"]) > limits["max_atoms"]:
                    raise ValueError("atom count exceeds limit")
                outputs = {}
                for name, step in steps.items():
                    row = dict(input=j, frame=count, step=name)
                    rows.append(row)
                    try:
                        dep = step.get("geometry_from")
                        if dep and dep not in outputs:
                            row.update(
                                status="blocked",
                                error=f"dependency {dep} has no converged geometry",
                            )
                            continue
                        geom, ref = outputs[dep] if dep else (g, label)
                        tags = set(item.get("risk_tags", []))
                        if any(
                            atomic_numbers[s]
                            in (*range(21, 31), *range(39, 49), *range(57, 81))
                            for s in geom["symbols"]
                        ):
                            tags.add("metal")
                        if tags - {"CT", "diradical", "metal", "MR-TADF"}:
                            raise ValueError("unknown risk tag")
                        p = profile(step, geom)
                        task = dict(
                            kind=step["kind"],
                            profile=p,
                            geometry=geom,
                            geometry_reference=ref,
                            limits=limits,
                            risk_tags=sorted(tags),
                            code_hash=code,
                            environment_hash=environment,
                        )
                        if step["kind"] == "delta_scf":
                            ions = step["ion_multiplicities"]
                            if geom["charge"] or set(ions) != {"cation", "anion"}:
                                raise ValueError(
                                    "neutral reference and explicit cation/anion multiplicities required"
                                )
                            task["ion_multiplicities"] = ions
                        attempt, cached = execute(task)
                        row.update(
                            result=os.path.relpath(attempt, batch),
                            cached=cached,
                            status="success",
                        )
                        if step["kind"] in ("ground_opt", "xtb_opt"):
                            outputs[name] = (
                                json.loads((attempt / "raw.json").read_text())[
                                    "geometry"
                                ],
                                p["id"] + " optimized: " + digest(task),
                            )
                    except Exception as e:
                        row.update(status="failed", error=str(e))
                    save(batch / "manifest.json", rows)
            if count == 0:
                raise ValueError("empty input")
        except Exception as e:
            rows.append(dict(input=j, status="failed", error=str(e)))
            save(batch / "manifest.json", rows)
    save(batch / "manifest.json", rows)
    return batch, all(r["status"] == "success" for r in rows)
