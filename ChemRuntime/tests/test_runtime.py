import json
import os
import subprocess
import time

import pytest
from pydantic import ValidationError

from chemruntime import store
from chemruntime.model import ROOT, Job


@pytest.fixture
def queue(tmp_path, monkeypatch):
    monkeypatch.setenv("CHEM_DATA", str(tmp_path))
    monkeypatch.setattr(store, "DATA", tmp_path)
    store.initialize()
    return tmp_path


def job(name, **overrides):
    payload = json.loads((ROOT / "examples" / (name + ".json")).read_text())
    return Job.model_validate(payload | overrides)


def record(jid):
    with store.tx() as con:
        return store.get(con, jid)


def cli(*args, check=True):
    return subprocess.run(
        [str(ROOT / "chem"), *args], text=True, capture_output=True, check=check
    )


@pytest.mark.parametrize(
    "invalid",
    [
        {"charge": 1},
        {"multiplicity": 2},
        {"xyz": "1\nH\nH nan 0 0"},
        {"parameters": {"cmd": "ls"}},
    ],
)
def test_input_contract(invalid):
    with pytest.raises(ValidationError):
        job("pyscf-rhf", **invalid)


def test_priority_dedup_cancel_and_retry(queue):
    low = store.submit(job("pyscf-rhf"))
    high = store.submit(job("rdkit-conformer", priority=4))
    assert store.submit(job("pyscf-rhf")) == low
    r = store.claim()
    assert r["job_id"] == high
    cli("cancel", low)
    assert record(low)["status"] == "CANCELLED"
    retry = cli("retry", low).stdout.strip()
    assert record(retry)["provenance"]["parent"] == low


def test_real_reference_cache_and_checkpoint(queue):
    j = job("pyscf-rhf")
    jid = store.submit(j)
    cli("work")
    r = record(jid)
    assert r["status"] == "SUCCEEDED", r
    folder = store.directory(r)
    assert (
        abs(
            json.loads((folder / "values.json").read_text())["total_energy"]
            + 1.1167593074
        )
        < 1e-8
    )
    assert store.submit(j) == jid
    new = cli("retry", jid, "--resume").stdout.strip()
    cli("work")
    assert record(new)["status"] == "SUCCEEDED"
    assert "restart.chk" in [x["path"] for x in record(new)["input_files"]]
    for k in [jid, new]:
        (queue / "jobs" / k / "values.json").write_text("{}")
    assert store.submit(j) not in (jid, new)


def test_cancel_running_and_timeout(queue):
    j = job("crest-search")
    jid = store.submit(j)
    worker = subprocess.Popen([str(ROOT / "chem"), "work"])
    try:
        deadline = time.monotonic() + 20
        while not record(jid).get("process") and time.monotonic() < deadline:
            time.sleep(0.05)
        proc = record(jid)["process"]
        cli("cancel", jid)
        worker.wait(timeout=20)
        assert record(jid)["status"] == "CANCELLED" and not store.same_process(proc)
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()
    jid = store.submit(job("crest-search", resources={"timeout_s": 1}))
    cli("work")
    assert record(jid)["error"]["kind"] == "TIMEOUT"


def test_abandoned_owner_and_unavailable(queue):
    blocked = store.submit(Job(engine="orca", task_type="singlepoint"))
    assert record(blocked)["status"] == "BLOCKED"
    jid = store.submit(job("pyscf-rhf"))
    r = store.claim()
    with store.tx() as con:
        r["owner"] = [os.getpid(), 0]
        store.save(con, r)
        store.recover(con)
    assert record(jid)["error"]["kind"] == "WORKER_LOST"


def test_pool_limits(queue):
    (queue / "limits.json").write_text('{"concurrent":2,"threads":2,"memory_mb":2048}')
    jobs = [store.submit(job("rdkit-conformer"), fresh=True) for _ in range(3)]
    assert {store.claim()["job_id"], store.claim()["job_id"]} == set(jobs[:2])
    assert store.claim() is None
    with pytest.raises(ValueError):
        store.submit(job("pyscf-rhf", resources={"threads": 3}))


def test_worker_loss_stops_live_process_group(queue):
    jid = store.submit(job("crest-search"))
    worker = subprocess.Popen([str(ROOT / "chem"), "work"])
    try:
        deadline = time.monotonic() + 20
        while (
            not (queue / "jobs" / jid / "stdout.log").exists()
            and time.monotonic() < deadline
        ):
            time.sleep(0.05)
        while not record(jid).get("process") and time.monotonic() < deadline:
            time.sleep(0.05)
        identity = record(jid)["process"]
        worker.kill()
        worker.wait(timeout=10)
        cli("list")
        deadline = time.monotonic() + 3
        while store.same_process(identity) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert record(jid)["error"]["kind"] == "WORKER_LOST"
        assert not store.same_process(identity)
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()


def test_analytic_validation_rejects_bad_energy():
    from chemruntime.reference import check

    assert not check("pyscf-rhf", None, {"total_energy": 0.0}, {})[0]


def test_parallel_batch(queue):
    result = cli(
        "batch",
        str(ROOT / "examples/crest-search.json"),
        str(ROOT / "examples/pyscf-rhf.json"),
    )
    ids = result.stdout.split()
    cli("work")
    a, b = (record(j) for j in ids)
    assert a["status"] == b["status"] == "SUCCEEDED"
    assert max(a["timestamps"]["start"], b["timestamps"]["start"]) < min(
        a["timestamps"]["end"], b["timestamps"]["end"]
    )


def test_tampered_input(queue):
    jid = store.submit(job("rdkit-conformer"))
    (queue / "jobs" / jid / "input.json").write_text("{}")
    cli("work")
    assert record(jid)["status"] == "FAILED"
    assert record(jid)["error"]["kind"] == "EXECUTOR"


@pytest.mark.parametrize("name", ["xtb-singlepoint", "gromacs-argon_regression"])
def test_native_restart(queue, name):
    if name.startswith("gromacs"):
        from chemruntime.model import DATA

        archive = "regressiontests-2026.3.tar.gz"
        (queue / archive).symlink_to(DATA / archive)
    j = job(name)
    jid = store.submit(j)
    cli("work")
    child = cli("retry", jid, "--resume").stdout.strip()
    cli("work")
    r = record(child)
    assert r["status"] == "SUCCEEDED", r
    v = json.loads((store.directory(r) / "values.json").read_text())
    if name.startswith("gromacs"):
        assert v["frames"] == 21 and v["max_absolute_difference"] < 0.01
    else:
        assert abs(v["total_energy"] + 5.07038309789) < 1e-7


def test_memory_budget_terminates_process(queue, monkeypatch):
    # Exercise the controller with a bounded allocation, without a chemistry backend.
    import sys
    import threading

    task = store.submit(job("rdkit-conformer", resources={"memory_mb": 128}))
    r = store.claim()
    original = subprocess.Popen

    def allocate(argv, **opts):
        program = "import sys,time; sys.stdin.readline(); block=bytearray(144*1024*1024); time.sleep(6)"
        return original([sys.executable, "-Ic", program], **opts)

    monkeypatch.setattr(store.subprocess, "Popen", allocate)
    store.execute(r, threading.Event())
    result = record(task)
    assert result["error"]["kind"] == "MEMORY"
    assert result["metrics"]["peak_tree_rss_bytes_sampled"] > 128 * 1048576
