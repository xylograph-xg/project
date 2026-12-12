import json
import shutil
import signal
import subprocess
import time

import numpy as np
import pytest

from mdworkbench.analysis import read
from mdworkbench.common import ROOT, run
from mdworkbench.oled import network
from mdworkbench.packing import pack
from mdworkbench.quantum import extract
from mdworkbench.workflow import audit_processed, water


@pytest.fixture(scope="module")
def work():
    return water() / "execution"


def test_packing_layers(tmp_path):
    src = ROOT / "examples/packing"
    c = json.loads((src / "mixture.json").read_text())
    c.update(box_nm=[4, 4, 6], total=8)
    for i, g in enumerate(c["components"]):
        shutil.copy(src / g["structure"], tmp_path / g["structure"])
        g["region_nm"] = [0, 0, i * 3, 4, 4, i * 3 + 2.5]
    path = tmp_path / "layer.json"
    path.write_text(json.dumps(c))
    out = pack(path)
    r = json.loads((out / "report.json").read_text())
    assert r["status"] == "PACKED_GEOMETRY" and sum(r["composition"]["counts"]) == 8


def test_bad_topology(work, tmp_path):
    ff = json.loads((work / "forcefield.json").read_text())
    gro = (work / "start.gro").read_text()
    path = tmp_path / "wrong.gro"
    path.write_text(gro.replace("OW", "XX", 1))
    with pytest.raises(ValueError):
        audit_processed(work / "em.top", path, ff)
    ff["molecular_charges"]["SOL"] = 1.0
    with pytest.raises(ValueError):
        audit_processed(work / "em.top", work / "start.gro", ff)
    shutil.copytree(work.parent / "input", tmp_path / "bad")
    bad = tmp_path / "bad"
    top = bad / "system.top"
    top.write_text(top.read_text().replace("SOL 216", "SOL 215"))
    with pytest.raises(RuntimeError):
        run(
            [
                "gmx",
                "grompp",
                "-f",
                "em.mdp",
                "-p",
                "system.top",
                "-c",
                "start.gro",
                "-o",
                "bad.tpr",
            ],
            bad,
            "rejected.log",
        )
    assert "does not match topology" in (bad / "rejected.log").read_text()


def test_formats_and_export(work, tmp_path):
    frames = read(work / "sample.tpr", work / "sample.xtc", 0, 6)
    spec = json.loads((ROOT / "examples/water-export.json").read_text())
    spec["sampling"] = {"method": "frames", "frames": [4]}
    out = extract(frames, spec)
    packet = json.loads((out / "packet.json").read_text())
    frame = packet["frames"][0]
    assert frame["frame_index"] == 4 and len(frame["environment"]) >= 1
    coords = np.loadtxt(out / frame["xyz"], skiprows=2, usecols=[1, 2, 3])
    assert np.linalg.norm(coords[1] - coords[0]) == pytest.approx(1.0, abs=0.02)
    for suffix in ("pdb", "trr"):
        path = tmp_path / f"frame.{suffix}"
        run(
            [
                "gmx",
                "trjconv",
                "-f",
                str(work / "sample.xtc"),
                "-s",
                str(work / "sample.tpr"),
                "-o",
                str(path),
                "-dump",
                "0",
            ],
            tmp_path,
            suffix + ".log",
            "System\n",
        )
        f = read(path) if suffix == "pdb" else read(work / "sample.gro", path)
        assert np.max(np.abs(f.coordinates[0] - frames.coordinates[0])) < 0.0002
    graph = network(frames, [{"selection": "molnum 0"}, {"selection": "molnum 1"}], 1.5)
    assert len(graph["edges"]) == 6


def test_signal_and_resume(work, tmp_path):
    # Independent run of the same TPR, terminated through the normal OS interface.
    args = [
        "gmx",
        "mdrun",
        "-s",
        str(work / "sample.tpr"),
        "-deffnm",
        "irq",
        "-ntmpi",
        "1",
        "-ntomp",
        "1",
        "-nb",
        "cpu",
    ]
    with (tmp_path / "signal.log").open("w") as log:
        proc = subprocess.Popen(args, cwd=tmp_path, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 15
            while not (tmp_path / "irq.xtc").exists():
                if proc.poll() is not None or time.monotonic() > deadline:
                    pytest.fail("没有进入写轨迹阶段")
                time.sleep(0.005)
            proc.send_signal(signal.SIGTERM)
            assert proc.wait(timeout=20) in (0, 1)
            assert "Received the TERM signal" in (tmp_path / "signal.log").read_text()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    import re

    dump = run(["gmx", "dump", "-cp", "irq.cpt"], tmp_path, "interrupt-cpt.log")
    step = int(re.search(r"^step\s*=\s*(\d+)", dump, re.MULTILINE)[1])
    assert 0 < step < 1000
    run(args + ["-cpi", "irq.cpt", "-append"], tmp_path, "resume.log")
    f = read(work / "sample.tpr", tmp_path / "irq.xtc")
    assert len(f.times) == 101 and f.times[-1] == pytest.approx(2.0)


def test_independent_rdf(work):
    from itertools import combinations

    import mdtraj as mt

    from mdworkbench.analysis import rdf

    t = mt.load_xtc(str(work / "sample.xtc"), top=str(work / "sample.gro"))[:5]
    f = read(work / "sample.tpr", work / "sample.xtc", 0, 5)
    oxy = f.ids("name OW")
    r, y = mt.compute_rdf(
        t, np.array(list(combinations(oxy, 2))), r_range=[0, 0.75], n_bins=15
    )
    ours = rdf(f, oxy, oxy, np.linspace(0, 0.75, 16), True)
    # XTC rounding and the two readers' single precision box handling can move a boundary pair.
    assert r[0] == pytest.approx(0.025) and np.max(np.abs(y - ours)) < 0.004


def test_torsion_and_centers():
    from mdworkbench.analysis import dihedral

    points = np.array([[[0, 1, 0], [0, 0, 0], [1, 0, 0], [1, 0, 1]]], float)
    assert dihedral(points) == pytest.approx([90.0])


def test_workbench_resume(monkeypatch):
    from mdworkbench import workflow

    folder = workflow.prepare_water()
    original = workflow.run

    def controlled(args, cwd, log, *other, **kwargs):
        if log == "nvt-run.log":
            original(args + ["-nsteps", "80"], cwd, log)
            raise InterruptedError("测试在已写检查点处暂停")
        return original(args, cwd, log, *other, **kwargs)

    monkeypatch.setattr(workflow, "run", controlled)
    with pytest.raises(InterruptedError):
        workflow.execute(folder, production=False)
    monkeypatch.setattr(workflow, "run", original)
    result = workflow.resume_run(folder)
    stages = json.loads((result / "simulation.json").read_text())["stages"]
    assert [s["stage"] for s in stages] == ["em", "nvt", "sample"]
    assert stages[-1]["frames"] == 101
