import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache

import psutil

from .model import DATA, METHOD, PREFIX, ROOT, digest, sha, write_json

BIN = {
    "xtb": "xtb",
    "crest": "crest",
    "gromacs": "gmx",
    "packmol": "packmol",
    "openbabel": "obabel",
}
THREADS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "OPENMM_CPU_THREADS",
    "BLIS_NUM_THREADS",
)


def now():
    return datetime.now(UTC).isoformat()


@lru_cache
def environment():
    files = sorted((PREFIX / "conda-meta").glob("*.json"))
    metadata = [json.loads(p.read_text()) for p in files]
    versions = {p["name"]: p["version"] for p in metadata}
    identity = digest(
        json.dumps(
            [(p["name"], p["version"], p["build"], p.get("sha256")) for p in metadata]
        ).encode()
    )
    code = digest(
        "".join(sha(p) for p in sorted((ROOT / "chemruntime").glob("*.py"))).encode()
    )
    return versions, identity, code


def initialize():
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "jobs").mkdir(exist_ok=True)
    with sqlite3.connect(DATA / "queue.sqlite") as con:
        con.execute("pragma journal_mode=WAL")
        con.execute(
            "create table if not exists jobs(id text primary key, key text, status text, priority int, record text)"
        )
        con.execute("create index if not exists by_key on jobs(key,status)")
    with tx():
        if not (DATA / "limits.json").exists():
            write_json(
                DATA / "limits.json", {"concurrent": 2, "threads": 4, "memory_mb": 8192}
            )
    write_json(
        DATA / "reverse-index.json",
        {
            "source": os.path.relpath(ROOT, DATA),
            "producer": os.path.relpath(ROOT / "chemruntime", DATA),
            "consumer": os.path.relpath(ROOT / "chem", DATA),
            "environment": os.path.relpath(PREFIX, DATA),
            "items": [
                "jobs/",
                "queue.sqlite",
                "limits.json",
                "machine_inventory.json",
                "环境审计.md",
                "reference-results.json",
                "验收.md",
                "regressiontests-2026.3.tar.gz",
                "validation-tblite/",
                "tests/",
                "*.log",
            ],
        },
    )


@contextmanager
def tx():
    con = sqlite3.connect(DATA / "queue.sqlite", timeout=30)
    try:
        con.execute("begin immediate")
        yield con
        con.commit()
    finally:
        con.close()


def directory(r):
    return DATA / "jobs" / r["job_id"]


def save(con, r):
    con.execute(
        "insert or replace into jobs values(?,?,?,?,?)",
        (r["job_id"], r["fingerprint"], r["status"], r["priority"], json.dumps(r)),
    )
    write_json(directory(r) / "record.json", r)


def get(con, job_id):
    row = con.execute("select record from jobs where id=?", (job_id,)).fetchone()
    if not row:
        raise ValueError("未知任务 " + job_id)
    return json.loads(row[0])


def records(con, status):
    return [
        json.loads(row[0])
        for row in con.execute(
            "select record from jobs where status=? order by priority desc,rowid",
            (status,),
        )
    ]


def same_process(identity):
    if not identity:
        return False
    try:
        p = psutil.Process(identity[0])
        return p.create_time() == identity[1] and p.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def recover(con):
    for r in records(con, "RUNNING"):
        if same_process(r["owner"]):
            continue
        child = r.get("process")
        if same_process(child):
            kill_group(child[0])
        inputs = {f["path"] for f in r["input_files"]}
        folder = directory(r)
        r["output_files"] = manifest(
            folder,
            sorted(
                str(p.relative_to(folder))
                for p in folder.rglob("*")
                if p.is_file()
                and str(p.relative_to(folder)) not in inputs | {"record.json"}
            ),
        )
        r.update(
            status="FAILED",
            error={
                "kind": "WORKER_LOST",
                "message": "上次执行器中断，请核对日志后重试",
            },
        )
        r["timestamps"]["end"] = now()
        save(con, r)


def manifest(folder, names):
    return [
        {"path": p, "sha256": sha(folder / p)} for p in names if (folder / p).is_file()
    ]


def intact(r):
    return all(
        (directory(r) / x["path"]).is_file()
        and sha(directory(r) / x["path"]) == x["sha256"]
        for x in r["output_files"] + r["input_files"]
    )


def submit(job, fresh=False, parent=None, resume=False):
    versions, env_id, code = environment()
    obj = job.model_dump()
    limits = pool_limits()
    if any(obj["resources"][k] > limits[k] for k in ("threads", "memory_mb")):
        raise ValueError("资源超过队列总预算")
    key = digest(
        json.dumps(
            [{k: v for k, v in obj.items() if k != "priority"}, env_id, code],
            sort_keys=True,
        ).encode()
    )
    with tx() as con:
        recover(con)
        if not fresh:
            for row in con.execute(
                "select record from jobs where key=? and status in ('PENDING','RUNNING','SUCCEEDED')",
                (key,),
            ):
                previous = json.loads(row[0])
                if previous["status"] != "SUCCEEDED" or (
                    previous["scientific_validation"] != "REFERENCE_FAILED"
                    and intact(previous)
                ):
                    return previous["job_id"]
        jid = uuid.uuid4().hex
        folder = DATA / "jobs" / jid

        files = ["input.json"]
        checkpoints = []
        if resume:
            prev = get(con, parent)
            if prev["fingerprint"] != key or not intact(prev):
                raise ValueError("上一轮归档或执行环境已变化")
            if job.engine == "pyscf":
                checkpoints = [("scf.chk", "restart.chk")]
            elif job.engine == "xtb":
                checkpoints = [("xtbrestart", "restart.xtb")]
            elif job.task_type == "argon_regression":
                checkpoints = [
                    ("checkpoint/" + f, "restart/" + f)
                    for f in (
                        "argon.cpt",
                        "argon.edr",
                        "argon.log",
                        "argon.trr",
                        "argon.tpr",
                    )
                ]
            if not checkpoints or not all(
                (directory(prev) / src).is_file() for src, _ in checkpoints
            ):
                raise ValueError("此任务没有可用的受支持检查点")
        folder.mkdir()
        write_json(folder / "input.json", obj)
        for src, dst in checkpoints:
            (folder / dst).parent.mkdir(exist_ok=True)
            shutil.copyfile(directory(prev) / src, folder / dst)
            files.append(dst)
        supported = job.engine in METHOD and versions.get(job.engine)
        if job.engine in BIN:
            supported = supported and os.access(
                PREFIX / "bin" / BIN[job.engine], os.X_OK
            )
        r = {k: v for k, v in obj.items() if k not in ("smiles", "xyz")}
        r.update(
            schema_version=1,
            job_id=jid,
            fingerprint=key,
            engine_version=versions.get(job.engine),
            environment_id=env_id,
            method="Lennard-Jones/MD"
            if job.task_type == "argon_regression"
            else METHOD.get(job.engine),
            input_files=manifest(folder, files),
            output_files=[],
            status="PENDING" if supported else "BLOCKED",
            scientific_validation="UNVERIFIED",
            timestamps={"created": now()},
            error=None
            if supported
            else {"kind": "UNAVAILABLE", "message": "没有经过验证的本地执行后端"},
            provenance={"executor": "local", "parent": parent, "adapter_sha256": code},
        )
        save(con, r)
        return jid


def claim(only=None):
    limits = pool_limits()
    with tx() as con:
        recover(con)
        running = records(con, "RUNNING")
        if len(running) >= limits["concurrent"]:
            return None
        for r in records(con, "PENDING"):
            if only and only != r["job_id"]:
                continue
            if any(r["resources"][k] > limits[k] for k in ("threads", "memory_mb")):
                r.update(
                    status="BLOCKED",
                    error={"kind": "RESOURCE_LIMIT", "message": "资源池预算低于请求"},
                )
                save(con, r)
                continue
            if any(
                sum(j["resources"][k] for j in running) + r["resources"][k] > limits[k]
                for k in ("threads", "memory_mb")
            ):
                continue
            r.update(
                status="RUNNING", owner=[os.getpid(), psutil.Process().create_time()]
            )
            r["timestamps"]["start"] = now()
            save(con, r)
            return r
    return None


def execute(r, stop=None):
    folder = directory(r)
    resources = r["resources"]
    env = dict(os.environ, **{k: str(resources["threads"]) for k in THREADS})
    env.update(
        CHEM_DATA=str(DATA),
        OMP_MAX_ACTIVE_LEVELS="1",
        OMP_STACKSIZE="16M",
        MPLCONFIGDIR=str(DATA / "mpl"),
        XTBPATH=str(PREFIX / "share/xtb"),
        PATH=str(PREFIX / "bin") + os.pathsep + env["PATH"],
    )
    env["CHEM_OWNER_PID"] = str(os.getpid())
    start = time.monotonic()
    peak = 0
    cpu_times = {}
    proc = None
    error = None
    code = None
    try:
        if not intact(r) or environment()[1:] != (
            r["environment_id"],
            r["provenance"]["adapter_sha256"],
        ):
            raise ValueError("输入、执行环境或适配器自提交后发生变化")
        with (
            (folder / "stdout.log").open("wb") as out,
            (folder / "stderr.log").open("wb") as err,
        ):
            proc = subprocess.Popen(
                [sys.executable, "-IB", str(ROOT / "scripts/main.py"), "_engine"],
                cwd=folder,
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=err,
                env=env,
                start_new_session=True,
            )
            root = psutil.Process(proc.pid)
            with tx() as con:
                r = get(con, r["job_id"])
                r["process"] = [proc.pid, root.create_time()]
                save(con, r)
            proc.stdin.write(b"go\n")
            proc.stdin.close()
            while proc.poll() is None:
                mem = 0
                for p in [root] + root.children(recursive=True):
                    try:
                        with p.oneshot():
                            mem += p.memory_info().rss
                            used = p.cpu_times()
                            cpu_times[(p.pid, p.create_time())] = (
                                used.user + used.system
                            )
                    except psutil.NoSuchProcess:
                        pass
                peak = max(peak, mem)
                with tx() as con:
                    cancelled = get(con, r["job_id"]).get("cancel_requested")
                cancelled = cancelled or (stop and stop.is_set())
                if (
                    cancelled
                    or time.monotonic() - start > resources["timeout_s"]
                    or mem > resources["memory_mb"] * 1048576
                ):
                    kind = (
                        "CANCELLED"
                        if cancelled
                        else (
                            "MEMORY"
                            if mem > resources["memory_mb"] * 1048576
                            else "TIMEOUT"
                        )
                    )
                    error = {"kind": kind, "message": "执行器已终止任务进程组"}
                    break
                time.sleep(0.1)
    except Exception as exc:
        error = {"kind": "EXECUTOR", "message": str(exc)}
    finally:
        if proc:
            kill_group(proc.pid)
            code = proc.wait()
    if not error and (code or not (folder / "values.json").is_file()):
        error = {"kind": "ENGINE_FAILURE", "message": "请查看 stderr.log 和 stdout.log"}
        if (folder / "failure.json").exists():
            error = json.loads((folder / "failure.json").read_text())
    with tx() as con:
        r = get(con, r["job_id"])
        if r.get("cancel_requested"):
            error = {"kind": "CANCELLED", "message": "用户取消"}
        generated = {
            "input.xyz",
            "pack.inp",
            "water.gro",
            "water.top",
            "em.mdp",
            "conf.gro",
            "topol.top",
            "grompp.mdp",
            "reference_s.edr",
        }
        r["input_files"] += manifest(folder, sorted(generated))
        inputs = {f["path"] for f in r["input_files"]}
        r.update(
            status="SUCCEEDED"
            if not error
            else ("CANCELLED" if error["kind"] == "CANCELLED" else "FAILED"),
            error=error,
            exit_code=code,
            metrics={
                "wall_s": time.monotonic() - start,
                "cpu_s_sampled": sum(cpu_times.values()),
                "peak_tree_rss_bytes_sampled": peak,
            },
            output_files=manifest(
                folder,
                sorted(
                    str(p.relative_to(folder))
                    for p in folder.rglob("*")
                    if p.is_file()
                    and str(p.relative_to(folder)) not in inputs | {"record.json"}
                ),
            ),
        )
        r["timestamps"]["end"] = now()
        save(con, r)


def _consume(only=None, stop=None):
    while not (stop and stop.is_set()):
        r = claim(only)
        if r:
            execute(r, stop)
        else:
            with tx() as con:
                recover(con)
                if only and get(con, only)["status"] not in ("PENDING", "RUNNING"):
                    return
                if not only and not records(con, "PENDING"):
                    return
            time.sleep(0.25)


def drain(only=None):
    if only:
        return _consume(only)
    from concurrent.futures import ThreadPoolExecutor

    n = pool_limits()["concurrent"]
    stop = threading.Event()
    handlers = {
        sig: signal.signal(sig, lambda *_: stop.set())
        for sig in (signal.SIGINT, signal.SIGTERM)
    }
    try:
        with ThreadPoolExecutor(max_workers=n) as pool:
            workers = [pool.submit(_consume, None, stop) for _ in range(n)]
            for worker in workers:
                worker.result()
    finally:
        for sig, previous in handlers.items():
            signal.signal(sig, previous)
    if stop.is_set():
        raise SystemExit(130)


def pool_limits():
    limits = json.loads((DATA / "limits.json").read_text())
    for name, upper in [("concurrent", 64), ("threads", 256), ("memory_mb", 1048576)]:
        value = limits.get(name)
        if type(value) is not int or not 1 <= value <= upper:
            raise ValueError(f"limits.json 参数无效 {name}")
    return limits
